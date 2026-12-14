"""Идемпотентные задачи Celery для очередей `catalog_processing` и `model_io`."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID

from celery.exceptions import SoftTimeLimitExceeded
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import create_sync_engine_and_session
from app.logging_config import bind_log_context, clear_log_context, get_logger
from app.models import ProcessingJob, ProcessingStageRun, Product, ProductCard, SourceDocument
from app.parsers.factory import build_parser_registry
from app.providers.text_router import ProviderCycleExhausted
from app.schemas.enums import ProcessingOutcome, StageRunStatus, WorkflowStatus
from app.services.cancellation import (
    OperationCancelledError,
    OperationPausedError,
    OperationStoppedError,
)
from app.services.document_parse import parse_source_document
from app.services.job_pipeline import continue_after_parse
from app.services.job_pipeline.cards import build_text_provider, generate_cards_for_job
from app.services.job_pipeline.matching import match_and_merge_job_products
from app.services.job_pipeline.stages import JobCancelled, check_job_cancelled
from app.services.job_progress import completed_file_document_ids
from app.services.outbox import enqueue_outbox_event
from app.services.s3 import S3StorageService
from app.services.stage_runs import load_latest_stage_attempts
from app.workers.celery_app import celery_app

logger = get_logger(__name__)


MAX_FILE_ROUNDS = 3
STALE_GENERATION_MINUTES = 15


def _count_job_cards(session: Session, job_id: UUID) -> int:
    """Возвращает количество уже созданных карточек в задаче."""
    return int(
        session.execute(select(func.count(ProductCard.id)).where(ProductCard.processing_job_id == job_id)).scalar_one()
        or 0
    )


def _finalize_interrupted_job(
    session: Session,
    *,
    job: ProcessingJob,
    reason_code: str,
    reason_message: str,
    cancel_if_empty: bool = False,
) -> dict[str, str]:
    """Корректно завершает прерванную задачу: сохраняет готовые карточки или переводит в FAILED/CANCELLED."""
    cards_count = _count_job_cards(session, job.id)
    snapshot = dict(job.settings_snapshot or {})
    snapshot["last_interruption"] = {
        "code": reason_code,
        "message": reason_message,
        "cards_created": cards_count,
        "at": datetime.now(UTC).isoformat(),
    }
    job.settings_snapshot = snapshot
    if cards_count > 0:
        job.workflow_status = WorkflowStatus.READY_FOR_REVIEW.value
        job.processing_outcome = ProcessingOutcome.COMPLETED_WITH_ERRORS.value
        job.error_summary = reason_message
        session.commit()
        return {"status": "partial_ready", "job_id": str(job.id), "cards": str(cards_count), "reason": reason_code}
    if cancel_if_empty:
        job.workflow_status = WorkflowStatus.CANCELLED.value
        job.processing_outcome = ProcessingOutcome.CANCELLED.value
        job.error_summary = reason_message
        session.commit()
        return {"status": "cancelled", "job_id": str(job.id), "reason": reason_code}
    job.workflow_status = WorkflowStatus.FAILED.value
    job.processing_outcome = ProcessingOutcome.FAILED.value
    job.error_summary = reason_message
    session.commit()
    return {"status": "failed", "job_id": str(job.id), "reason": reason_code}


def _pause_job_for_user(
    session: Session,
    *,
    job: ProcessingJob,
    document_id: UUID | None = None,
) -> dict[str, str]:
    """Фиксирует кооперативную паузу задачи с сохранением исходного этапа для возобновления."""
    snapshot = dict(job.settings_snapshot or {})
    if job.workflow_status != WorkflowStatus.PAUSED.value:
        snapshot["paused_from_status"] = job.workflow_status
    if document_id is not None:
        snapshot["paused_document_id"] = str(document_id)
    snapshot["paused_at"] = datetime.now(UTC).isoformat()
    job.settings_snapshot = snapshot
    job.workflow_status = WorkflowStatus.PAUSED.value
    job.processing_outcome = ProcessingOutcome.IN_PROGRESS.value
    session.commit()
    return {"status": "paused", "job_id": str(job.id)}


def _lock_job(session: Session, job_id: UUID) -> ProcessingJob:
    """Блокирует строку задачи и перечитывает её из базы.

    У сессии воркера `expire_on_commit=False`, поэтому объект в identity map хранит
    снимок `settings_snapshot` с начала задачи. `SELECT FOR UPDATE` без обновления
    вернул бы этот устаревший снимок, и параллельный воркер затёр бы чужие файлы.
    """
    job = session.get(ProcessingJob, job_id)
    if job is None:
        raise LookupError(job_id)
    session.refresh(job, with_for_update=True)
    return job


def _finish_document(session: Session, *, job_id: UUID, document_id: UUID, failed: bool, round_number: int = 1) -> None:
    """После обработки всех заявленных файлов ставит единую задачу сопоставления."""
    job = _lock_job(session, job_id)
    if job.workflow_status not in {WorkflowStatus.PROCESSING.value, WorkflowStatus.RETRYING_FILES.value}:
        return
    snapshot = dict(job.settings_snapshot or {})
    if int(snapshot.get("file_round") or 1) != round_number:
        return
    finished = set(snapshot.get("finished_documents") or [])
    failures = set(snapshot.get("failed_documents") or [])
    round_done = set(snapshot.get("round_done_documents") or [])
    if round_number == 1:
        round_done |= finished
    round_targets = set(snapshot.get("round_target_documents") or [])
    document_key = str(document_id)
    already_recorded = document_key in round_done
    if already_recorded and round_number != 1:
        return
    if not already_recorded:
        finished.add(document_key)
        round_done.add(document_key)
        if failed:
            failures.add(document_key)
        else:
            failures.discard(document_key)
    if round_number == 1:
        # Процент уже 100, когда у всех файлов успешно закрыто структурирование.
        # Дописываем такие файлы здесь, чтобы переход не ждал потерянный счётчик.
        recorded_before = set(finished)
        finished |= completed_file_document_ids(load_latest_stage_attempts(session, job_id)) - failures
        round_done |= finished
        if already_recorded and finished == recorded_before:
            return
    snapshot["finished_documents"] = sorted(finished)
    snapshot["failed_documents"] = sorted(failures)
    snapshot["round_done_documents"] = sorted(round_done)
    snapshot["recovery_queued"] = [value for value in snapshot.get("recovery_queued", []) if value != document_key]
    target_count = len(round_targets) if round_number > 1 else int(snapshot.get("expected_files") or 1)
    job.settings_snapshot = snapshot
    if len(round_done) >= target_count:
        if failures and round_number < MAX_FILE_ROUNDS and not snapshot.get("skip_file_retries"):
            next_round = round_number + 1
            snapshot["file_round"] = next_round
            snapshot["round_done_documents"] = []
            snapshot["round_target_documents"] = sorted(failures)
            snapshot["recovery_queued"] = []
            job.settings_snapshot = snapshot
            job.workflow_status = WorkflowStatus.RETRYING_FILES.value
            documents = session.execute(
                select(SourceDocument).where(SourceDocument.id.in_([UUID(value) for value in failures]))
            ).scalars()
            for document in documents:
                enqueue_outbox_event(
                    session,
                    event_type="document.retry_processing",
                    idempotency_key=f"document.retry:{job_id}:{document.id}:{next_round}",
                    payload={
                        "processing_job_id": str(job_id),
                        "source_document_id": str(document.id),
                        "storage_key": document.storage_key,
                        "round_number": next_round,
                    },
                    processing_job_id=job_id,
                )
        else:
            job.workflow_status = WorkflowStatus.MATCHING.value
            enqueue_outbox_event(
                session,
                event_type="job.finalize_products",
                idempotency_key=f"job.finalize_products:{job_id}",
                payload={"processing_job_id": str(job_id)},
                processing_job_id=job_id,
            )
    session.commit()


def _pause_for_ai_decision(session: Session, *, job_id: UUID, document_id: UUID) -> None:
    """Сохраняет остановку генерации и номер неудачного цикла провайдеров."""
    session.rollback()
    job = _lock_job(session, job_id)
    snapshot = dict(job.settings_snapshot or {})
    pending = set(snapshot.get("ai_pending_documents") or [])
    pending.add(str(document_id))
    snapshot["ai_pending_documents"] = sorted(pending)
    snapshot["ai_provider_rounds"] = int(snapshot.get("ai_provider_rounds") or 0) + 1
    job.settings_snapshot = snapshot
    job.workflow_status = WorkflowStatus.AWAITING_AI_DECISION.value
    job.processing_outcome = ProcessingOutcome.IN_PROGRESS.value
    run = session.execute(
        select(ProcessingStageRun)
        .where(
            ProcessingStageRun.processing_job_id == job_id,
            ProcessingStageRun.source_document_id == document_id,
            ProcessingStageRun.stage_name == "card_content",
        )
        .order_by(ProcessingStageRun.created_at.desc())
        .limit(1)
    ).scalar_one_or_none()
    if run is not None:
        run.status = StageRunStatus.PAUSED.value
        run.error_code = "AI_PROVIDERS_UNAVAILABLE"
    session.commit()
    resume_card_generation_stage.apply_async(
        args=[str(job_id), str(document_id)],
        kwargs={"expected_ai_round": snapshot["ai_provider_rounds"]},
        countdown=90,
    )


@celery_app.task(
    name="app.workers.tasks.process_document_stage",
    soft_time_limit=None,
    time_limit=None,
)
def process_document_stage(
    job_id: str,
    document_id: str,
    object_key: str,
    round_number: int = 1,
    *,
    resume_attempt: int = 0,
) -> dict[str, str]:
    """`source_parse`, затем подготовка карточек до READY_FOR_REVIEW (без publish)."""
    settings = get_settings()
    engine, session_factory = create_sync_engine_and_session(settings.sync_database_url)
    clear_log_context()
    bind_log_context(job_id=job_id, document_id=document_id, resume_attempt=resume_attempt, file_round=round_number)
    logger.info("process_document_stage_started", object_key=object_key)
    try:
        with session_factory() as session:
            session.info["processing_job_id"] = UUID(job_id)
            session.info["file_round"] = round_number
            check_job_cancelled(session, UUID(job_id))
            job = session.get(ProcessingJob, UUID(job_id))
            if job is None or int((job.settings_snapshot or {}).get("file_round") or 1) != round_number:
                return {"status": "superseded", "job_id": job_id, "document_id": document_id}
            document = session.get(SourceDocument, UUID(document_id))
            if document is None:
                logger.warning("process_document_stage_missing_document", object_key=object_key)
                return {
                    "status": "missing_document",
                    "job_id": job_id,
                    "document_id": document_id,
                    "object_key": object_key,
                }
            check_job_cancelled(session, UUID(job_id))
            try:
                from app.services.cancellation import (
                    OperationCancelledError,
                    check_cancelled,
                    get_cancellation_registry,
                )

                cancel_check = get_cancellation_registry(settings.redis_url).make_cancel_check(job_id)
                check_cancelled(cancel_check, stage="process_document_stage", job_id=job_id)
            except OperationCancelledError:
                return {"status": "cancelled", "job_id": job_id, "document_id": document_id}
            except Exception:  # noqa: BLE001
                pass
            storage = S3StorageService(settings)
            content = storage.get_object_bytes(
                bucket=settings.s3_quarantine_bucket,
                key=object_key,
                version_id=document.verified_object_version_id,
            )
            mime_type = document.detected_mime_type or document.declared_mime_type or "application/octet-stream"
            parsed = parse_source_document(
                session,
                registry=build_parser_registry(settings),
                source_document=document,
                content=content,
                mime_type=mime_type,
                commit_progress=True,
            )
            logger.info(
                "source_parse_completed",
                stage_run_id=str(parsed.stage_run_id),
                blocks_created=parsed.blocks_created,
                cache_hit=parsed.cache_hit,
                mime_type=mime_type,
            )
            check_job_cancelled(session, UUID(job_id))
            try:
                pipeline = continue_after_parse(
                    session,
                    settings,
                    job_id=UUID(job_id),
                    document_id=UUID(document_id),
                    content=content,
                    commit_progress=True,
                    generate_cards=False,
                )
            except ProviderCycleExhausted:
                session.rollback()
                _finish_document(
                    session, job_id=UUID(job_id), document_id=UUID(document_id), failed=True, round_number=round_number
                )
                return {"status": "partial", "job_id": job_id, "document_id": document_id}
            check_job_cancelled(session, UUID(job_id))
            session.commit()
            _finish_document(
                session,
                job_id=UUID(job_id),
                document_id=UUID(document_id),
                failed=pipeline.needs_vlm_resume,
                round_number=round_number,
            )
            logger.info(
                "process_document_stage_completed",
                cards=pipeline.cards,
                products=pipeline.products,
                resume_scheduled=False,
            )
            return {
                "status": "parsed" if not parsed.cache_hit else "cache_hit",
                "job_id": job_id,
                "document_id": document_id,
                "object_key": object_key,
                "stage_run_id": str(parsed.stage_run_id),
                "blocks_created": str(parsed.blocks_created),
                "cards": str(pipeline.cards),
                "products": str(pipeline.products),
                "resume_scheduled": "false",
            }
    except JobCancelled:
        logger.info("process_document_stage_cancelled", object_key=object_key)
        return {"status": "cancelled", "job_id": job_id, "document_id": document_id, "object_key": object_key}
    except Exception:
        logger.exception("process_document_stage_failed", object_key=object_key)
        with session_factory() as failure_session:
            _finish_document(
                failure_session,
                job_id=UUID(job_id),
                document_id=UUID(document_id),
                failed=True,
                round_number=round_number,
            )
        return {"status": "failed", "job_id": job_id, "document_id": document_id}
    finally:
        clear_log_context()
        engine.dispose()


@celery_app.task(name="app.workers.tasks.finalize_job_products", soft_time_limit=None, time_limit=None)
def finalize_job_products(job_id: str) -> dict[str, str]:
    """После всех файлов сопоставляет товары и только затем создаёт карточки."""
    settings = get_settings()
    engine, session_factory = create_sync_engine_and_session(settings.sync_database_url)
    try:
        with session_factory() as session:
            job_uuid = UUID(job_id)
            session.info["processing_job_id"] = job_uuid
            job = session.get(ProcessingJob, job_uuid)
            if job is None or job.workflow_status == WorkflowStatus.CANCELLED.value:
                return {"status": "cancelled", "job_id": job_id}
            if job.workflow_status != WorkflowStatus.MATCHING.value:
                return {"status": "superseded", "job_id": job_id}
            product_ids = list(
                session.execute(
                    select(Product.id).where(Product.processing_job_id == job_uuid).order_by(Product.created_at)
                ).scalars()
            )
            if len(product_ids) > 1:
                match_and_merge_job_products(
                    session,
                    job_id=job_uuid,
                    new_product_ids=product_ids[1:],
                    provider=build_text_provider(settings),
                )
            job.workflow_status = WorkflowStatus.GENERATING_CARDS.value
            session.commit()
            if not product_ids:
                job.workflow_status = WorkflowStatus.DONE.value
                job.processing_outcome = ProcessingOutcome.COMPLETED_WITH_ERRORS.value
                session.commit()
                return {"status": "empty", "job_id": job_id}
            document_id = session.execute(
                select(SourceDocument.id).where(SourceDocument.processing_job_id == job_uuid).limit(1)
            ).scalar_one()
            try:
                cards = generate_cards_for_job(
                    session,
                    settings,
                    job=job,
                    document_id=document_id,
                    input_fp="job_finalized",
                    max_cards=settings.pipeline_max_cards,
                    commit_progress=True,
                )
            except ProviderCycleExhausted:
                _pause_for_ai_decision(session, job_id=job_uuid, document_id=document_id)
                return {"status": "awaiting_ai", "job_id": job_id}
            except OperationPausedError:
                return _pause_job_for_user(session, job=job, document_id=document_id)
            except OperationStoppedError:
                return _finalize_interrupted_job(
                    session,
                    job=job,
                    reason_code="STOPPED_BY_USER",
                    reason_message="Обработка остановлена пользователем; готовые карточки сохранены.",
                    cancel_if_empty=True,
                )
            except OperationCancelledError:
                job.workflow_status = WorkflowStatus.CANCELLED.value
                job.processing_outcome = ProcessingOutcome.CANCELLED.value
                session.commit()
                return {"status": "cancelled", "job_id": job_id}
            except SoftTimeLimitExceeded:
                logger.warning("finalize_job_products_soft_time_limit", job_id=job_id)
                return _finalize_interrupted_job(
                    session,
                    job=job,
                    reason_code="SOFT_TIME_LIMIT_EXCEEDED",
                    reason_message="Превышен лимит времени воркера; уже созданные карточки доступны для проверки.",
                )
            job.workflow_status = WorkflowStatus.READY_FOR_REVIEW.value
            job.processing_outcome = (
                ProcessingOutcome.COMPLETED_WITH_ERRORS.value
                if (job.settings_snapshot or {}).get("failed_documents")
                or (job.settings_snapshot or {}).get("missing_uploads")
                else ProcessingOutcome.COMPLETED.value
            )
            session.commit()
            return {"status": "completed", "job_id": job_id, "cards": str(cards)}
    finally:
        engine.dispose()


@celery_app.task(name="app.workers.tasks.resume_card_generation_stage", soft_time_limit=None, time_limit=None)
def resume_card_generation_stage(
    job_id: str, document_id: str, *, expected_ai_round: int | None = None
) -> dict[str, str]:
    """Продолжает генерацию оставшихся карточек после решения пользователя."""
    settings = get_settings()
    engine, session_factory = create_sync_engine_and_session(settings.sync_database_url)
    try:
        with session_factory() as session:
            session.info["processing_job_id"] = UUID(job_id)
            job = session.get(ProcessingJob, UUID(job_id))
            if job is None or job.workflow_status == WorkflowStatus.CANCELLED.value:
                return {"status": "cancelled", "job_id": job_id, "document_id": document_id}
            if expected_ai_round is not None:
                if (
                    job.workflow_status != WorkflowStatus.AWAITING_AI_DECISION.value
                    or int((job.settings_snapshot or {}).get("ai_provider_rounds") or 0) != expected_ai_round
                    or (job.settings_snapshot or {}).get("card_generation_mode") == "deterministic"
                ):
                    return {"status": "superseded", "job_id": job_id, "document_id": document_id}
                job.workflow_status = WorkflowStatus.PROCESSING.value
                session.commit()
            try:
                cards = generate_cards_for_job(
                    session,
                    settings,
                    job=job,
                    document_id=UUID(document_id),
                    input_fp="ai_decision_resume",
                    max_cards=settings.pipeline_max_cards,
                    commit_progress=True,
                )
            except ProviderCycleExhausted:
                _pause_for_ai_decision(session, job_id=UUID(job_id), document_id=UUID(document_id))
                return {"status": "awaiting_ai_decision", "job_id": job_id, "document_id": document_id}
            except OperationPausedError:
                return _pause_job_for_user(session, job=job, document_id=UUID(document_id))
            except OperationStoppedError:
                return _finalize_interrupted_job(
                    session,
                    job=job,
                    reason_code="STOPPED_BY_USER",
                    reason_message="Обработка остановлена пользователем; готовые карточки сохранены.",
                    cancel_if_empty=True,
                )
            except OperationCancelledError:
                job.workflow_status = WorkflowStatus.CANCELLED.value
                job.processing_outcome = ProcessingOutcome.CANCELLED.value
                session.commit()
                return {"status": "cancelled", "job_id": job_id, "document_id": document_id}
            except SoftTimeLimitExceeded:
                logger.warning("resume_card_generation_soft_time_limit", job_id=job_id)
                return _finalize_interrupted_job(
                    session,
                    job=job,
                    reason_code="SOFT_TIME_LIMIT_EXCEEDED",
                    reason_message="Превышен лимит времени воркера; уже созданные карточки доступны для проверки.",
                )
            session.refresh(job)
            if job.workflow_status != WorkflowStatus.AWAITING_AI_DECISION.value:
                job.workflow_status = WorkflowStatus.READY_FOR_REVIEW.value
                job.processing_outcome = (
                    ProcessingOutcome.COMPLETED_WITH_ERRORS.value
                    if (job.settings_snapshot or {}).get("failed_documents")
                    or (job.settings_snapshot or {}).get("missing_uploads")
                    else ProcessingOutcome.COMPLETED.value
                )
            session.commit()
            return {"status": "completed", "job_id": job_id, "document_id": document_id, "cards": str(cards)}
    finally:
        engine.dispose()


@celery_app.task(name="app.workers.tasks.reconcile_stale_stage_runs")
def reconcile_stale_stage_runs() -> dict[str, str | int]:
    """Возобновляет осиротевшие документы после потери worker, сохраняя чекпоинты."""
    settings = get_settings()
    engine, session_factory = create_sync_engine_and_session(settings.sync_database_url)
    cutoff = datetime.now(UTC) - timedelta(minutes=35)
    queued = 0
    completed = 0
    try:
        with session_factory() as session:
            jobs = list(
                session.execute(
                    select(ProcessingJob).where(
                        ProcessingJob.workflow_status.in_(
                            [
                                WorkflowStatus.PROCESSING.value,
                                WorkflowStatus.RETRYING_FILES.value,
                            ]
                        )
                    )
                ).scalars()
            )
            for job in jobs:
                snapshot = dict(job.settings_snapshot or {})
                round_number = int(snapshot.get("file_round") or 1)
                done = set(snapshot.get("round_done_documents") or [])
                if round_number == 1:
                    done |= set(snapshot.get("finished_documents") or [])
                targets = set(snapshot.get("round_target_documents") or [])
                documents = list(
                    session.execute(select(SourceDocument).where(SourceDocument.processing_job_id == job.id)).scalars()
                )
                recovery_queued = set(snapshot.get("recovery_queued") or [])
                recovery_attempts = dict(snapshot.get("recovery_attempts") or {})
                for document in documents:
                    doc_id = str(document.id)
                    if doc_id in done or (round_number > 1 and doc_id not in targets):
                        continue
                    runs = list(
                        session.execute(
                            select(ProcessingStageRun)
                            .where(
                                ProcessingStageRun.processing_job_id == job.id,
                                ProcessingStageRun.source_document_id == document.id,
                            )
                            .order_by(ProcessingStageRun.created_at.desc())
                        ).scalars()
                    )
                    latest_at = max((run.updated_at for run in runs), default=document.created_at)
                    if latest_at is not None and latest_at.tzinfo is None:
                        latest_at = latest_at.replace(tzinfo=UTC)
                    structuring_done = any(
                        run.stage_name == "product_structuring" and run.status == StageRunStatus.SUCCEEDED.value
                        for run in runs
                    )
                    stage_busy = any(
                        run.status in {StageRunStatus.RUNNING.value, StageRunStatus.PAUSED.value} for run in runs
                    )
                    if round_number == 1 and structuring_done and not stage_busy:
                        _finish_document(
                            session, job_id=job.id, document_id=document.id, failed=False, round_number=round_number
                        )
                        recovery_queued.discard(doc_id)
                        completed += 1
                        continue
                    if document.scan_status != "CLEAN" or latest_at is None or latest_at > cutoff:
                        continue
                    attempt_key = f"{round_number}:{doc_id}"
                    attempts = int(recovery_attempts.get(attempt_key) or 0)
                    if doc_id in recovery_queued and attempts >= 2:
                        _finish_document(
                            session, job_id=job.id, document_id=document.id, failed=True, round_number=round_number
                        )
                        recovery_queued.discard(doc_id)
                        completed += 1
                        continue
                    for run in runs:
                        if run.status == StageRunStatus.RUNNING.value:
                            run.status = StageRunStatus.FAILED.value
                            run.finished_at = datetime.now(UTC)
                            run.error_code = "WORKER_LOST"
                            run.checkpoint = {**(run.checkpoint or {}), "vlm_incomplete": True}
                    enqueue_outbox_event(
                        session,
                        event_type="document.retry_processing",
                        idempotency_key=f"document.recover:{job.id}:{document.id}:{round_number}:{attempts + 1}",
                        payload={
                            "processing_job_id": str(job.id),
                            "source_document_id": doc_id,
                            "storage_key": document.storage_key,
                            "round_number": round_number,
                        },
                        processing_job_id=job.id,
                    )
                    recovery_queued.add(doc_id)
                    recovery_attempts[attempt_key] = attempts + 1
                    queued += 1
                if recovery_queued:
                    refreshed = session.get(ProcessingJob, job.id)
                    if refreshed is None:
                        continue
                    current = dict(refreshed.settings_snapshot or {})
                    if int(current.get("file_round") or 1) != round_number:
                        continue
                    current["recovery_queued"] = sorted(recovery_queued)
                    current["recovery_attempts"] = recovery_attempts
                    refreshed.settings_snapshot = current
                    session.commit()
                current = dict(job.settings_snapshot or {})
                finished = set(current.get("finished_documents") or [])
                expected = int(current.get("expected_files") or 1)
                job_created = job.created_at.replace(tzinfo=UTC) if job.created_at.tzinfo is None else job.created_at
                if (
                    round_number == 1
                    and job.workflow_status == WorkflowStatus.PROCESSING.value
                    and job_created <= cutoff
                    and len(documents) < expected
                    and len(finished) == len(documents)
                ):
                    current["missing_uploads"] = expected - len(documents)
                    job.settings_snapshot = current
                    if documents:
                        job.workflow_status = WorkflowStatus.MATCHING.value
                        enqueue_outbox_event(
                            session,
                            event_type="job.finalize_products",
                            idempotency_key=f"job.finalize_products:{job.id}",
                            payload={"processing_job_id": str(job.id)},
                            processing_job_id=job.id,
                        )
                    else:
                        job.workflow_status = WorkflowStatus.FAILED.value
                        job.processing_outcome = ProcessingOutcome.FAILED.value
                        job.error_summary = "Не удалось получить ни одного файла."
                    session.commit()

            # Отслеживание реально зависших задач генерации/матчинга по отсутствию прогресса (heartbeat)
            stale_gen_cutoff = datetime.now(UTC) - timedelta(minutes=STALE_GENERATION_MINUTES)
            stalled_jobs = list(
                session.execute(
                    select(ProcessingJob).where(
                        ProcessingJob.workflow_status.in_(
                            [
                                WorkflowStatus.GENERATING_CARDS.value,
                                WorkflowStatus.MATCHING.value,
                            ]
                        )
                    )
                ).scalars()
            )
            for stalled_job in stalled_jobs:
                runs = list(
                    session.execute(
                        select(ProcessingStageRun).where(ProcessingStageRun.processing_job_id == stalled_job.id)
                    ).scalars()
                )
                timestamps = [stalled_job.updated_at] + [r.updated_at for r in runs if r.updated_at is not None]
                latest_activity = max(
                    (ts.replace(tzinfo=UTC) if ts.tzinfo is None else ts for ts in timestamps if ts is not None),
                    default=None,
                )
                if latest_activity is None or latest_activity > stale_gen_cutoff:
                    continue
                for run in runs:
                    if run.status == StageRunStatus.RUNNING.value:
                        run.status = StageRunStatus.FAILED.value
                        run.finished_at = datetime.now(UTC)
                        run.error_code = "STALLED_NO_PROGRESS"
                _finalize_interrupted_job(
                    session,
                    job=stalled_job,
                    reason_code="STALLED_NO_PROGRESS",
                    reason_message="Генерация остановилась без прогресса; готовые карточки переведены на проверку.",
                )
                completed += 1
            return {"status": "checked", "queued": queued, "completed": completed}
    finally:
        engine.dispose()
