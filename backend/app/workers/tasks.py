"""Идемпотентные задачи Celery для очередей `catalog_processing` и `model_io`."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import create_sync_engine_and_session
from app.logging_config import bind_log_context, clear_log_context, get_logger
from app.models import ProcessingJob, ProcessingStageRun, SourceDocument
from app.parsers.factory import build_parser_registry
from app.providers.text_router import ProviderCycleExhausted
from app.schemas.enums import ProcessingOutcome, StageRunStatus, WorkflowStatus
from app.services.document_parse import parse_source_document
from app.services.job_pipeline import continue_after_parse
from app.services.job_pipeline.cards import generate_cards_for_job
from app.services.job_pipeline.stages import JobCancelled, check_job_cancelled
from app.services.s3 import S3StorageService
from app.workers.celery_app import celery_app

logger = get_logger(__name__)


def _pause_for_ai_decision(session: Session, *, job_id: UUID, document_id: UUID) -> None:
    """Сохраняет остановку генерации и номер неудачного цикла провайдеров."""
    session.rollback()
    job = session.execute(select(ProcessingJob).where(ProcessingJob.id == job_id).with_for_update()).scalar_one()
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


@celery_app.task(
    name="app.workers.tasks.process_document_stage",
    soft_time_limit=1800,
    time_limit=1860,
)
def process_document_stage(
    job_id: str,
    document_id: str,
    object_key: str,
    *,
    resume_attempt: int = 0,
) -> dict[str, str]:
    """`source_parse`, затем подготовка карточек до READY_FOR_REVIEW (без publish)."""
    settings = get_settings()
    engine, session_factory = create_sync_engine_and_session(settings.sync_database_url)
    clear_log_context()
    bind_log_context(job_id=job_id, document_id=document_id, resume_attempt=resume_attempt)
    logger.info("process_document_stage_started", object_key=object_key)
    try:
        with session_factory() as session:
            session.info["processing_job_id"] = UUID(job_id)
            check_job_cancelled(session, UUID(job_id))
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
                )
            except ProviderCycleExhausted:
                _pause_for_ai_decision(session, job_id=UUID(job_id), document_id=UUID(document_id))
                return {"status": "awaiting_ai_decision", "job_id": job_id, "document_id": document_id}
            resume_scheduled = False
            if pipeline.needs_vlm_resume and resume_attempt < settings.vlm_max_resume_attempts:
                job = session.get(ProcessingJob, UUID(job_id))
                if job is not None:
                    job.workflow_status = WorkflowStatus.PROCESSING.value
                process_document_stage.apply_async(
                    args=[job_id, document_id, object_key],
                    kwargs={"resume_attempt": resume_attempt + 1},
                    countdown=30,
                )
                resume_scheduled = True
            check_job_cancelled(session, UUID(job_id))
            session.commit()
            logger.info(
                "process_document_stage_completed",
                cards=pipeline.cards,
                products=pipeline.products,
                resume_scheduled=resume_scheduled,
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
                "resume_scheduled": "true" if resume_scheduled else "false",
            }
    except JobCancelled:
        logger.info("process_document_stage_cancelled", object_key=object_key)
        return {"status": "cancelled", "job_id": job_id, "document_id": document_id, "object_key": object_key}
    except Exception:
        logger.exception("process_document_stage_failed", object_key=object_key)
        raise
    finally:
        clear_log_context()
        engine.dispose()


@celery_app.task(name="app.workers.tasks.resume_card_generation_stage", soft_time_limit=1800, time_limit=1860)
def resume_card_generation_stage(job_id: str, document_id: str) -> dict[str, str]:
    """Продолжает генерацию оставшихся карточек после решения пользователя."""
    settings = get_settings()
    engine, session_factory = create_sync_engine_and_session(settings.sync_database_url)
    try:
        with session_factory() as session:
            session.info["processing_job_id"] = UUID(job_id)
            job = session.get(ProcessingJob, UUID(job_id))
            if job is None or job.workflow_status == WorkflowStatus.CANCELLED.value:
                return {"status": "cancelled", "job_id": job_id, "document_id": document_id}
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
            session.refresh(job)
            if job.workflow_status != WorkflowStatus.AWAITING_AI_DECISION.value:
                job.workflow_status = WorkflowStatus.READY_FOR_REVIEW.value
                job.processing_outcome = ProcessingOutcome.COMPLETED.value
            session.commit()
            return {"status": "completed", "job_id": job_id, "document_id": document_id, "cards": str(cards)}
    finally:
        engine.dispose()


@celery_app.task(name="app.workers.tasks.run_model_io_stage")
def run_model_io_stage(job_id: str, stage_run_id: str) -> dict[str, str]:
    """Каркасная задача сетевого вызова модели в выделенном пуле `model_io`."""
    return {"status": "accepted", "job_id": job_id, "stage_run_id": stage_run_id}


@celery_app.task(name="app.workers.tasks.reconcile_stale_stage_runs")
def reconcile_stale_stage_runs() -> dict[str, str]:
    """Периодическая сверка зависших запусков этапов (`ReconciliationJob`)."""
    return {"status": "checked"}
