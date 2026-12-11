"""Общий доступ к ProcessingJob для API-слоя."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy.orm import Session

from app.errors import AppError, ErrorCategory
from app.models import ProcessingJob


def get_processing_job_or_404(session: Session, job_id: UUID) -> ProcessingJob:
    """Загрузка задачи либо 404 `JOB_NOT_FOUND`."""
    job = session.get(ProcessingJob, job_id)
    if job is None:
        raise AppError(
            code="JOB_NOT_FOUND",
            message="Задача не найдена.",
            category=ErrorCategory.BUSINESS_VALIDATION,
            http_status=404,
            retryable=False,
        )
    return job
