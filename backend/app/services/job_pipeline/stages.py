"""Управление этапами пайплайна, чекпоинтами и регистрацией проблем обработки."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import ProcessingIssue, ProcessingJob, ProcessingStageRun
from app.schemas.enums import StageRunStatus, WorkflowStatus

# `card_content` RUNNING без прогресса дольше этого порога = потерянный воркер.
STALE_GENERATION_MINUTES = 15


@dataclass(slots=True)
class PipelineResult:
    """Сводка подготовки карточек для ответа Celery-задачи."""

    evidence: int = 0
    products: int = 0
    variants: int = 0
    cards: int = 0
    needs_vlm_resume: bool = False


def is_stale_stage_run(run: ProcessingStageRun, *, stale_minutes: int = STALE_GENERATION_MINUTES) -> bool:
    """`RUNNING`-этап без обновлений дольше порога считается потерянным воркером."""
    updated_at = run.updated_at
    if updated_at is None:
        return False
    if updated_at.tzinfo is None:
        updated_at = updated_at.replace(tzinfo=UTC)
    return updated_at <= datetime.now(UTC) - timedelta(minutes=stale_minutes)


class JobCancelled(Exception):
    """Задача остановлена пользователем."""


def check_job_cancelled(session: Session, job_id: UUID) -> None:
    """Читает актуальный статус без сброса локальных изменений пайплайна."""
    with session.no_autoflush:
        status = session.execute(
            select(ProcessingJob.workflow_status).where(ProcessingJob.id == job_id)
        ).scalar_one_or_none()
    if status == WorkflowStatus.CANCELLED.value:
        session.rollback()
        raise JobCancelled


def commit_if_enabled(session: Session, commit_progress: bool) -> None:
    """Фиксирует промежуточный прогресс в БД, если включён режим живого обновления."""
    job_id = session.info.get("processing_job_id")
    if job_id is not None:
        check_job_cancelled(session, job_id)
    session.flush()
    if commit_progress:
        session.commit()


def start_stage(
    session: Session,
    *,
    job_id: UUID,
    document_id: UUID | None,
    stage_name: str,
    input_fp: str | None = None,
) -> ProcessingStageRun:
    """Создаёт и регистрирует запуск этапа пайплайна со статусом RUNNING."""
    run = ProcessingStageRun(
        processing_job_id=job_id,
        source_document_id=document_id,
        stage_name=stage_name,
        status=StageRunStatus.RUNNING.value,
        attempt=1,
        input_fingerprint=input_fp,
        checkpoint={},
        started_at=datetime.now(UTC),
    )
    session.add(run)
    session.flush()
    return run


def finish_stage(
    run: ProcessingStageRun,
    *,
    status: StageRunStatus,
    checkpoint: dict[str, Any] | None = None,
    error: str | None = None,
) -> None:
    """Завершает этап пайплайна, фиксируя статус, чекпоинт и ошибку при наличии."""
    run.status = status.value
    run.finished_at = datetime.now(UTC)
    if checkpoint is not None:
        run.checkpoint = checkpoint
    if error:
        run.error_code = "PIPELINE_STAGE_FAILED"
        run.error_message = error[:1000]


def record_pipeline_issue(
    session: Session,
    *,
    job_id: UUID,
    document_id: UUID,
    stage_run_id: UUID,
    scope_type: str,
    code: str,
    message: str,
    severity: str = "WARNING",
    retryable: bool = True,
    details: dict[str, Any] | None = None,
) -> None:
    """Сохраняет предупреждение или ошибку этапа в таблице ProcessingIssue."""
    session.add(
        ProcessingIssue(
            processing_job_id=job_id,
            source_document_id=document_id,
            stage_run_id=stage_run_id,
            scope_type=scope_type,
            severity=severity,
            code=code,
            message=message[:1000],
            retryable=retryable,
            details=details or {},
        )
    )
