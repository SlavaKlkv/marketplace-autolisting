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
from app.models import ProcessingJob, ProcessingStageRun, ProductCard
from app.schemas.enums import ProcessingOutcome, StageRunStatus, WorkflowStatus
from app.services.clarification import list_clarifications
from app.services.quality_report import build_quality_report, compute_quality_metrics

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


_TERMINAL_WORKFLOW = frozenset({WorkflowStatus.DONE.value, WorkflowStatus.FAILED.value})


def _get_job_or_404(session: Session, job_id: UUID) -> ProcessingJob:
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
    return job


@router.get("/{job_id}/progress", response_model=JobProgressResponse)
def get_job_progress(job_id: UUID, session: Session = Depends(get_sync_session)) -> JobProgressResponse:
    """Сводка этапов, карточек и уточнений задачи для опроса (polling) прогресса."""
    job = _get_job_or_404(session, job_id)
    # Для каждого этапа учитывается последняя попытка (перезапуск не завышает общее число этапов)
    latest: dict[tuple[str, str, str], ProcessingStageRun] = {}
    for run in session.query(ProcessingStageRun).filter(ProcessingStageRun.processing_job_id == job_id):
        key = (run.stage_name, str(run.source_document_id), str(run.page_id))
        if key not in latest or run.attempt > latest[key].attempt:
            latest[key] = run
    statuses = [run.status for run in latest.values()]
    done = {StageRunStatus.SUCCEEDED.value, StageRunStatus.SKIPPED.value}
    total = len(statuses)
    finished = sum(1 for status in statuses if status in done)
    cards = session.query(ProductCard).filter(ProductCard.processing_job_id == job_id, ProductCard.is_latest.is_(True))
    card_statuses = [card.approval_status for card in cards]
    open_questions = [item for item in list_clarifications(session, job_id) if item.status != "RESOLVED"]
    return JobProgressResponse(
        job_id=job.id,
        workflow_status=job.workflow_status,
        processing_outcome=job.processing_outcome,
        stages_total=total,
        stages_succeeded=finished,
        stages_failed=sum(1 for status in statuses if status == StageRunStatus.FAILED.value),
        stages_running=sum(1 for status in statuses if status == StageRunStatus.RUNNING.value),
        percent=round(100 * finished / total) if total else 0,
        cards_total=len(card_statuses),
        cards_approved=sum(1 for status in card_statuses if status == "APPROVED"),
        open_clarifications=len(open_questions),
        current_clarification_id=job.current_clarification_id,
        is_terminal=job.workflow_status in _TERMINAL_WORKFLOW,
    )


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


@router.get("/{job_id}/quality-report", response_model=QualityReportResponse)
def get_quality_report(
    job_id: UUID,
    persist: bool = False,
    session: Session = Depends(get_sync_session),
) -> QualityReportResponse:
    """Считает отчёт качества по задаче; `persist=true` сохраняет его в `processing_quality_reports`."""
    job = _get_job_or_404(session, job_id)
    if persist:
        report = build_quality_report(session, job_id)
        session.commit()
        return QualityReportResponse(
            job_id=job_id,
            persisted=True,
            approved_cards_count=report.approved_cards_count,
            ai_cost_actual=report.ai_cost_actual,
            ai_cost_estimated=report.ai_cost_estimated,
            ai_cost_unknown=report.ai_cost_unknown,
            ai_cost_currency=report.ai_cost_currency,
            metrics=report.metrics,
        )
    metrics = compute_quality_metrics(session, job_id)
    cost = metrics["ai"]["cost"]
    return QualityReportResponse(
        job_id=job_id,
        persisted=False,
        approved_cards_count=int(metrics["cards"]["approved"]),
        ai_cost_actual=Decimal(cost["actual"]) if cost["actual_calls"] else None,
        ai_cost_estimated=Decimal(cost["estimated"]) if cost["estimated_calls"] else None,
        ai_cost_unknown=bool(cost["unknown"]),
        ai_cost_currency=job.ai_budget_currency,
        metrics=metrics,
    )
