"""Маршруты управления задачами обработки ProcessingJob."""

from __future__ import annotations

from decimal import Decimal
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.deps import get_sync_session
from app.models import ProcessingJob
from app.schemas.enums import ProcessingOutcome, WorkflowStatus

router = APIRouter(prefix="/jobs", tags=["jobs"])


class CreateJobRequest(BaseModel):
    """Запрос создания задачи обработки."""

    task_description: str | None = None
    task_instructions: str | None = None
    external_user_id: str | None = None
    telegram_update_id: int | None = None


class JobResponse(BaseModel):
    """Ответ с идентификатором и статусами задачи."""

    id: UUID
    workflow_status: str
    processing_outcome: str
    task_description: str | None
    task_instructions: str | None


@router.post("", response_model=JobResponse)
def create_job(
    body: CreateJobRequest,
    session: Session = Depends(get_sync_session),
    settings: Settings = Depends(get_settings),
) -> JobResponse:
    """Создаёт ProcessingJob со снимком настроек обогащения и бюджета AI."""
    job = ProcessingJob(
        external_user_id=body.external_user_id,
        task_description=body.task_description,
        task_instructions=body.task_instructions,
        telegram_update_id=body.telegram_update_id,
        workflow_status=WorkflowStatus.AWAITING_UPLOAD.value,
        processing_outcome=ProcessingOutcome.IN_PROGRESS.value,
        max_ai_budget=Decimal(str(settings.max_ai_budget_per_job)),
        ai_budget_currency=settings.ai_budget_currency,
        enrichment_settings_snapshot={
            "external_search_enabled": settings.external_search_enabled,
            "ai_attribute_generation_enabled": settings.ai_attribute_generation_enabled,
        },
        settings_snapshot={
            "max_file_size_mib": settings.max_file_size_mib,
            "max_files_per_task": settings.max_files_per_task,
            "max_pdf_pages": settings.max_pdf_pages,
        },
    )
    session.add(job)
    session.commit()
    session.refresh(job)
    return JobResponse(
        id=job.id,
        workflow_status=job.workflow_status,
        processing_outcome=job.processing_outcome,
        task_description=job.task_description,
        task_instructions=job.task_instructions,
    )


@router.get("/{job_id}", response_model=JobResponse)
def get_job(job_id: UUID, session: Session = Depends(get_sync_session)) -> JobResponse:
    """Возвращает задачу по идентификатору."""
    from app.errors import AppError, ErrorCategory

    job = session.get(ProcessingJob, job_id)
    if job is None:
        raise AppError(
            code="JOB_NOT_FOUND",
            message="Задача не найдена.",
            category=ErrorCategory.BUSINESS_VALIDATION,
            http_status=404,
            retryable=False,
        )
    return JobResponse(
        id=job.id,
        workflow_status=job.workflow_status,
        processing_outcome=job.processing_outcome,
        task_description=job.task_description,
        task_instructions=job.task_instructions,
    )


class UpdateInstructionsRequest(BaseModel):
    """Обновление task_instructions до старта тяжёлой обработки."""

    task_instructions: str = Field(min_length=0)
    metadata: dict[str, Any] = Field(default_factory=dict)


@router.patch("/{job_id}/instructions", response_model=JobResponse)
def update_instructions(
    job_id: UUID,
    body: UpdateInstructionsRequest,
    session: Session = Depends(get_sync_session),
) -> JobResponse:
    """Сохраняет дополнительные инструкции к задаче из Mini App."""
    from app.errors import AppError, ErrorCategory

    job = session.get(ProcessingJob, job_id)
    if job is None:
        raise AppError(
            code="JOB_NOT_FOUND",
            message="Задача не найдена.",
            category=ErrorCategory.BUSINESS_VALIDATION,
            http_status=404,
            retryable=False,
        )
    job.task_instructions = body.task_instructions
    session.commit()
    session.refresh(job)
    return JobResponse(
        id=job.id,
        workflow_status=job.workflow_status,
        processing_outcome=job.processing_outcome,
        task_description=job.task_description,
        task_instructions=job.task_instructions,
    )
