"""Управление этапами пайплайна, чекпоинтами и регистрацией проблем обработки."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy.orm import Session

from app.models import ProcessingIssue, ProcessingStageRun
from app.schemas.enums import StageRunStatus


@dataclass(slots=True)
class PipelineResult:
    """Сводка подготовки карточек для ответа Celery-задачи."""

    evidence: int = 0
    products: int = 0
    variants: int = 0
    cards: int = 0
    needs_vlm_resume: bool = False


def commit_if_enabled(session: Session, commit_progress: bool) -> None:
    """Фиксирует промежуточный прогресс в БД, если включён режим живого обновления."""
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
