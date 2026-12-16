"""Общие хелперы этапов обработки задач (состояние job, документы, прерывания)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import ProcessingJob, ProcessingStageRun, ProductCard, SourceDocument
from app.schemas.enums import ProcessingOutcome, StageRunStatus, WorkflowStatus
from app.services.job_finalize import enqueue_job_finalize_products
from app.services.job_pipeline.stages import is_stale_stage_run
from app.services.job_progress import completed_file_document_ids
from app.services.job_uploads import count_job_documents
from app.services.outbox import enqueue_outbox_event
from app.services.stage_runs import load_latest_stage_attempts

MAX_FILE_ROUNDS = 3
# После последнего принятого файла, если declared expected_files больше факта.
MISSING_UPLOAD_GRACE_MINUTES = 3
# Задача старше этого срока закрывается принудительно (сутки), чтобы не висеть вечно.
JOB_MAX_WALL_MINUTES = 24 * 60
# SCANNING/AWAITING_UPLOAD: пользователь так и не загрузил файлы.
UPLOAD_DEADLINE_MINUTES = 30
# AWAITING_AI_DECISION/PAUSED: ожидание пользователя, а не подвисший процесс (7 суток).
WAITING_DEADLINE_MINUTES = 7 * 24 * 60
# Потерянный воркер: stage-run не обновлялся дольше этого порога.
WORKER_LOST_MINUTES = 15


def _count_job_cards(session: Session, job_id: UUID) -> int:
    """Возвращает количество уже созданных карточек в задаче."""
    return int(
        session.execute(select(func.count(ProductCard.id)).where(ProductCard.processing_job_id == job_id)).scalar_one()
        or 0
    )


def _running_card_content(session: Session, job_id: UUID) -> ProcessingStageRun | None:
    """Возвращает живой `card_content` RUNNING, если finalize/resume уже генерирует карточки.

    Осиротевший этап (воркер умер по `SoftTimeLimitExceeded` и не закрыл стадию)
    живым не считается: иначе resume и повторный finalize навсегда заблокированы.
    """
    run = session.execute(
        select(ProcessingStageRun)
        .where(
            ProcessingStageRun.processing_job_id == job_id,
            ProcessingStageRun.stage_name == "card_content",
            ProcessingStageRun.status == StageRunStatus.RUNNING.value,
        )
        .order_by(ProcessingStageRun.created_at.desc())
        .limit(1)
    ).scalar_one_or_none()
    if run is None or is_stale_stage_run(run):
        return None
    return run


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


def _round_target_count(session: Session, *, job_id: UUID, snapshot: dict[str, Any], round_number: int) -> int:
    """Число документов, которых ждём в текущем раунде (с учётом недогруза на round 1)."""
    round_targets = set(snapshot.get("round_target_documents") or [])
    if round_number > 1:
        return len(round_targets)
    declared = int(snapshot.get("expected_files") or 1)
    actual_docs = count_job_documents(session, job_id)
    # Клиент закрыл аплоад (или reconcile уже зафиксировал недобор) — не ждём
    # «призрачные» файлы сверх фактических SourceDocument.
    if snapshot.get("uploads_complete") and actual_docs > 0:
        if declared > actual_docs:
            snapshot["missing_uploads"] = declared - actual_docs
        snapshot["expected_files"] = actual_docs
        return actual_docs
    return declared


def _start_next_retry_round(
    session: Session, *, job: Any, job_id: UUID, snapshot: dict[str, Any], failures: set[str], round_number: int
) -> None:
    """Переводит задачу в `RETRYING_FILES` и ставит retry упавших документов."""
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


def _record_document_outcome(
    finished: set[str],
    round_done: set[str],
    failures: set[str],
    *,
    document_key: str,
    failed: bool,
) -> None:
    """Отмечает документ обработанным в раунде и обновляет список упавших."""
    finished.add(document_key)
    round_done.add(document_key)
    if failed:
        failures.add(document_key)
    else:
        failures.discard(document_key)


def _completed_documents(session: Session, job_id: UUID, failures: set[str]) -> set[str]:
    """Документы с успешно завершённым структурированием по последним попыткам стадий."""
    return completed_file_document_ids(load_latest_stage_attempts(session, job_id)) - failures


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
    document_key = str(document_id)
    already_recorded = document_key in round_done
    if already_recorded and round_number != 1:
        return
    if not already_recorded:
        _record_document_outcome(finished, round_done, failures, document_key=document_key, failed=failed)
    if round_number == 1:
        # Процент уже 100, когда у всех файлов успешно закрыто структурирование.
        # Дописываем такие файлы здесь, чтобы переход не ждал потерянный счётчик.
        recorded_before = set(finished)
        finished |= _completed_documents(session, job_id, failures)
        round_done |= finished
        if already_recorded and finished == recorded_before:
            return
    snapshot["finished_documents"] = sorted(finished)
    snapshot["failed_documents"] = sorted(failures)
    snapshot["round_done_documents"] = sorted(round_done)
    snapshot["recovery_queued"] = [value for value in snapshot.get("recovery_queued", []) if value != document_key]
    target_count = _round_target_count(session, job_id=job_id, snapshot=snapshot, round_number=round_number)
    job.settings_snapshot = snapshot
    if len(round_done) >= target_count:
        if failures and round_number < MAX_FILE_ROUNDS and not snapshot.get("skip_file_retries"):
            _start_next_retry_round(
                session, job=job, job_id=job_id, snapshot=snapshot, failures=failures, round_number=round_number
            )
        else:
            job.workflow_status = WorkflowStatus.MATCHING.value
            enqueue_job_finalize_products(session, job)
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
    from app.workers.tasks import resume_card_generation_stage

    resume_card_generation_stage.apply_async(
        args=[str(job_id), str(document_id)],
        kwargs={"expected_ai_round": snapshot["ai_provider_rounds"]},
    )
