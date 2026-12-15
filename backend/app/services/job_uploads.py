"""Синхронизация expected_files с фактически принятыми документами."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import ProcessingJob, SourceDocument
from app.schemas.enums import ProcessingOutcome, WorkflowStatus
from app.services.job_finalize import enqueue_job_finalize_products


def count_job_documents(session: Session, job_id: UUID) -> int:
    """Число SourceDocument, уже привязанных к задаче."""
    return int(
        session.execute(
            select(func.count()).select_from(SourceDocument).where(SourceDocument.processing_job_id == job_id)
        ).scalar_one()
        or 0
    )


def confirm_job_uploads(session: Session, job: ProcessingJob) -> ProcessingJob:
    """Фиксирует конец загрузки: expected_files = факт, при готовности файлов — finalize.

    Клиент заявляет expected_files до аплоада. Если часть файлов не доехала, задача
    иначе ждёт «призрачный» N-й файл и не переходит к карточкам.
    """
    if job.workflow_status not in {
        WorkflowStatus.AWAITING_UPLOAD.value,
        WorkflowStatus.PROCESSING.value,
        WorkflowStatus.SCANNING.value,
        WorkflowStatus.MATCHING.value,
    }:
        return job

    actual = count_job_documents(session, job.id)
    snapshot = dict(job.settings_snapshot or {})
    declared = int(snapshot.get("expected_files") or 0)
    if declared > actual:
        snapshot["missing_uploads"] = declared - actual
    snapshot["expected_files"] = max(actual, 1) if actual > 0 else max(declared, 1)
    snapshot["uploads_complete"] = True
    job.settings_snapshot = snapshot

    if actual == 0:
        if job.workflow_status in {WorkflowStatus.AWAITING_UPLOAD.value, WorkflowStatus.PROCESSING.value}:
            job.workflow_status = WorkflowStatus.FAILED.value
            job.processing_outcome = ProcessingOutcome.FAILED.value
            job.error_summary = "Не удалось получить ни одного файла."
        return job

    finished = set(snapshot.get("finished_documents") or [])
    round_done = set(snapshot.get("round_done_documents") or []) | finished
    if (
        job.workflow_status == WorkflowStatus.PROCESSING.value
        and len(round_done) >= actual
        and int(snapshot.get("file_round") or 1) == 1
    ):
        job.workflow_status = WorkflowStatus.MATCHING.value
        enqueue_job_finalize_products(session, job)
    return job
