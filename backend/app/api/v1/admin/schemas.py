"""Pydantic-схемы административного API диагностики обработки."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel

from app.models import ProcessingIssue, ProcessingJob, ProcessingStageRun


class AdminJobRow(BaseModel):
    """Строка списка задач."""

    id: UUID
    workflow_status: str
    processing_outcome: str
    external_user_id: str | None
    error_summary: str | None
    created_at: datetime | None
    updated_at: datetime | None
    archived_at: datetime | None = None


class AdminJobPage(BaseModel):
    """Страница списка задач: элементы и общее количество под фильтром."""

    items: list[AdminJobRow]
    total: int


class StageRunOut(BaseModel):
    """Попытка этапа обработки."""

    id: UUID
    stage_name: str
    status: str
    attempt: int
    source_document_id: UUID | None
    page_id: UUID | None
    cache_hit: bool
    error_code: str | None
    error_message: str | None


class IssueOut(BaseModel):
    """ProcessingIssue изолированной области."""

    id: UUID
    scope_type: str
    severity: str
    code: str
    message: str
    retryable: bool
    source_document_id: UUID | None
    page_id: UUID | None
    document_block_id: UUID | None
    stage_run_id: UUID | None


class PageOut(BaseModel):
    """Страница/лист исходного документа."""

    id: UUID
    source_document_id: UUID
    page_number: int
    source_locator: str
    page_role: str | None
    processing_status: str


class BlockOut(BaseModel):
    """DocumentBlock с источником и маршрутом извлечения."""

    id: UUID
    source_document_id: UUID
    page_id: UUID | None
    block_family: str
    block_type: str
    source_locator: str
    extraction_route: str | None
    raw_content: str | None


class EvidenceOut(BaseModel):
    """FieldEvidence с происхождением и статусом привязки."""

    id: UUID
    target_field: str
    association_status: str
    source_type: str
    raw_value: str | None
    normalized_candidate: str | None
    source_locator: str | None
    extraction_route: str | None
    publisher_domain: str | None
    canonical_url: str | None
    linked_entity_id: UUID | None


class PriceOut(BaseModel):
    """PriceObservation с подтверждённостью scope."""

    id: UUID
    amount: Decimal | None
    currency_code: str | None
    price_qualifier: str | None
    price_basis: str | None
    scope_confirmed: bool
    raw_text: str | None
    source_locator: str | None
    linked_product_id: UUID | None
    linked_variant_id: UUID | None


class AIModelUsageOut(BaseModel):
    """Сводка расхода по конкретной AI-модели в рамках задачи."""

    provider: str
    model_id: str
    calls: int
    input_tokens: int
    output_tokens: int
    is_paid: bool
    cost_amount: Decimal | None
    cost_estimated: bool
    currency_code: str


class JobDetail(BaseModel):
    """Диагностика задачи: статусы, счётчики, этапы и проблемы."""

    job: AdminJobRow
    task_description: str | None
    counts: dict[str, int]
    ai_usage_calls: int
    ai_models: list[AIModelUsageOut] = []
    stages: list[StageRunOut]
    issues: list[IssueOut]


class RestartRequest(BaseModel):
    """Адресный перезапуск неуспешных областей."""

    scope: Literal["failed", "stage", "page", "document"] = "failed"
    stage_run_id: UUID | None = None
    page_id: UUID | None = None
    source_document_id: UUID | None = None


class RestartedStage(BaseModel):
    """Новая попытка этапа, созданная перезапуском."""

    id: UUID
    stage_name: str
    attempt: int


class RestartResponse(BaseModel):
    """Результат перезапуска: новые попытки и событие outbox."""

    restarted: list[RestartedStage]
    outbox_event_id: UUID


def job_row(job: ProcessingJob) -> AdminJobRow:
    return AdminJobRow(
        id=job.id,
        workflow_status=job.workflow_status,
        processing_outcome=job.processing_outcome,
        external_user_id=job.external_user_id,
        error_summary=job.error_summary,
        created_at=job.created_at,
        updated_at=job.updated_at,
        archived_at=job.archived_at,
    )


def stage_out(run: ProcessingStageRun) -> StageRunOut:
    return StageRunOut(
        id=run.id,
        stage_name=run.stage_name,
        status=run.status,
        attempt=run.attempt,
        source_document_id=run.source_document_id,
        page_id=run.page_id,
        cache_hit=run.cache_hit,
        error_code=run.error_code,
        error_message=run.error_message,
    )


def issue_out(issue: ProcessingIssue) -> IssueOut:
    return IssueOut(
        id=issue.id,
        scope_type=issue.scope_type,
        severity=issue.severity,
        code=issue.code,
        message=issue.message,
        retryable=issue.retryable,
        source_document_id=issue.source_document_id,
        page_id=issue.page_id,
        document_block_id=issue.document_block_id,
        stage_run_id=issue.stage_run_id,
    )
