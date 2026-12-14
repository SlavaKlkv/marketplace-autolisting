"""Схемы запросов и ответов API задач обработки."""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field

from app.models import ProcessingJob


class CreateJobRequest(BaseModel):
    """Запрос создания задачи обработки."""

    task_description: str | None = None
    task_instructions: str | None = None
    external_user_id: str | None = None
    telegram_update_id: int | None = None
    expected_files: int = Field(default=1, ge=1)


class JobResponse(BaseModel):
    """Ответ с идентификатором и статусами задачи."""

    id: UUID
    workflow_status: str
    processing_outcome: str
    task_description: str | None
    task_instructions: str | None


def job_response(job: ProcessingJob) -> JobResponse:
    """Собирает стандартный ответ по модели задачи."""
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


class JobProgressResponse(BaseModel):
    """Состояние задачи для Live Progress в Mini App (клиент опрашивает endpoint по таймеру)."""

    job_id: UUID
    workflow_status: str
    processing_outcome: str
    stages_total: int
    stages_succeeded: int
    stages_failed: int
    stages_running: int
    percent: int
    cards_total: int
    cards_approved: int
    open_clarifications: int
    current_clarification_id: UUID | None
    is_terminal: bool
    ai_provider_rounds: int
    cards_expected: int
    current_stage: str | None
    files_done: int
    files_total: int
    file_round: int
    max_file_rounds: int
    retry_files_done: int
    retry_files_total: int


class AIDecisionRequest(BaseModel):
    """Выбор способа продолжения после недоступности AI-моделей."""

    decision: Literal["retry_ai", "deterministic"]


class QualityReportResponse(BaseModel):
    """ProcessingQualityReport: покрытие, конфликты, токены/стоимость и AI cost per approved card."""

    job_id: UUID
    persisted: bool
    approved_cards_count: int
    ai_cost_actual: Decimal | None
    ai_cost_estimated: Decimal | None
    ai_cost_unknown: bool
    ai_cost_currency: str
    metrics: dict[str, Any]
