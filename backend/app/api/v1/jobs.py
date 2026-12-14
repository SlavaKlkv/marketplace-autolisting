"""Маршруты управления задачами обработки ProcessingJob."""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header
from pydantic import BaseModel, Field
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.api.v1.job_access import get_processing_job_or_404
from app.api.v1.stage5_deps import is_ai_authorized
from app.config import Settings, get_settings
from app.deps import get_sync_session
from app.models import ProcessingJob
from app.schemas.enums import ProcessingOutcome, WorkflowStatus
from app.services.job_progress import build_job_progress
from app.services.outbox import enqueue_outbox_event
from app.services.quality_report import build_quality_report, compute_quality_metrics

router = APIRouter(prefix="/jobs", tags=["jobs"])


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


@router.post("", response_model=JobResponse)
def create_job(
    body: CreateJobRequest,
    session: Session = Depends(get_sync_session),
    settings: Settings = Depends(get_settings),
    x_ai_token: str | None = Header(default=None),
) -> JobResponse:
    """Создаёт ProcessingJob со снимком настроек обогащения, бюджета и режима AI-доступа."""
    ai_allowed = is_ai_authorized(settings, x_ai_token)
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
            "expected_files": body.expected_files,
            "max_file_size_mib": settings.max_file_size_mib,
            "max_files_per_task": settings.max_files_per_task,
            "max_pdf_pages": settings.max_pdf_pages,
            "card_generation_mode": "ai" if ai_allowed else "deterministic",
            "vlm_disabled": not ai_allowed,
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
    job = get_processing_job_or_404(session, job_id)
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
    job = get_processing_job_or_404(session, job_id)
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


@router.post("/{job_id}/skip-file-retries", response_model=JobResponse)
def skip_file_retries(job_id: UUID, session: Session = Depends(get_sync_session)) -> JobResponse:
    """Пропускает оставшиеся повторные круги и начинает сопоставление доступных данных."""
    from app.errors import AppError, ErrorCategory

    job = session.get(ProcessingJob, job_id, with_for_update=True)
    if job is None:
        get_processing_job_or_404(session, job_id)
        raise AssertionError("unreachable")
    if job.workflow_status != WorkflowStatus.RETRYING_FILES.value:
        raise AppError(
            code="FILE_RETRY_NOT_ACTIVE",
            message="Повторная обработка файлов сейчас не идёт.",
            category=ErrorCategory.BUSINESS_VALIDATION,
            http_status=409,
            retryable=False,
        )
    snapshot = dict(job.settings_snapshot or {})
    snapshot["skip_file_retries"] = True
    job.settings_snapshot = snapshot
    job.workflow_status = WorkflowStatus.MATCHING.value
    enqueue_outbox_event(
        session,
        event_type="job.finalize_products",
        idempotency_key=f"job.finalize_products:{job_id}",
        payload={"processing_job_id": str(job_id)},
        processing_job_id=job_id,
    )
    session.commit()
    return JobResponse(
        id=job.id,
        workflow_status=job.workflow_status,
        processing_outcome=job.processing_outcome,
        task_description=job.task_description,
        task_instructions=job.task_instructions,
    )


@router.post("/{job_id}/ai-decision", response_model=JobResponse)
def decide_ai_fallback(
    job_id: UUID, body: AIDecisionRequest, session: Session = Depends(get_sync_session)
) -> JobResponse:
    """Продолжает генерацию по явному решению пользователя."""
    from app.errors import AppError, ErrorCategory

    job = session.get(ProcessingJob, job_id, with_for_update=True)
    if job is None:
        get_processing_job_or_404(session, job_id)
        raise AssertionError("unreachable")
    if job.workflow_status != WorkflowStatus.AWAITING_AI_DECISION.value:
        raise AppError(
            code="AI_DECISION_NOT_PENDING",
            message="Решение по AI-моделям сейчас не требуется.",
            category=ErrorCategory.BUSINESS_VALIDATION,
            http_status=409,
            retryable=False,
        )
    snapshot = dict(job.settings_snapshot or {})
    pending = list(snapshot.get("ai_pending_documents") or [])
    snapshot["card_generation_mode"] = "deterministic" if body.decision == "deterministic" else "ai"
    snapshot["ai_pending_documents"] = []
    job.settings_snapshot = snapshot
    job.workflow_status = WorkflowStatus.PROCESSING.value
    for document_id in pending:
        enqueue_outbox_event(
            session,
            event_type="job.resume_card_generation",
            idempotency_key=f"job.ai_resume:{job_id}:{document_id}:{snapshot['ai_provider_rounds']}",
            payload={"processing_job_id": str(job_id), "source_document_id": document_id},
            processing_job_id=job_id,
        )
    session.commit()
    return JobResponse(
        id=job.id,
        workflow_status=job.workflow_status,
        processing_outcome=job.processing_outcome,
        task_description=job.task_description,
        task_instructions=job.task_instructions,
    )


_ACTIVE_PROCESS_STATUSES = (
    WorkflowStatus.DRAFT.value,
    WorkflowStatus.AWAITING_UPLOAD.value,
    WorkflowStatus.SCANNING.value,
    WorkflowStatus.PROCESSING.value,
    WorkflowStatus.RETRYING_FILES.value,
    WorkflowStatus.MATCHING.value,
    WorkflowStatus.WEB_ENRICHMENT.value,
    WorkflowStatus.GENERATING_CARDS.value,
    WorkflowStatus.PAUSED.value,
    WorkflowStatus.AWAITING_CLARIFICATION.value,
    WorkflowStatus.AWAITING_AI_DECISION.value,
    WorkflowStatus.EXPORTING.value,
)

_PAUSABLE_PROCESS_STATUSES = (
    WorkflowStatus.SCANNING.value,
    WorkflowStatus.PROCESSING.value,
    WorkflowStatus.RETRYING_FILES.value,
    WorkflowStatus.MATCHING.value,
    WorkflowStatus.WEB_ENRICHMENT.value,
    WorkflowStatus.GENERATING_CARDS.value,
)


@router.post("/{job_id}/pause", response_model=JobResponse)
def pause_job(job_id: UUID, session: Session = Depends(get_sync_session)) -> JobResponse:
    """Ставит активную обработку задачи на паузу с возможностью возобновления."""
    job = get_processing_job_or_404(session, job_id)
    if job.workflow_status != WorkflowStatus.PAUSED.value:
        if job.workflow_status not in _PAUSABLE_PROCESS_STATUSES:
            from app.errors import AppError, ErrorCategory

            raise AppError(
                code="JOB_NOT_PAUSABLE",
                message="Задачу нельзя поставить на паузу в текущем статусе.",
                category=ErrorCategory.BUSINESS_VALIDATION,
                http_status=409,
                retryable=False,
            )
        snapshot = dict(job.settings_snapshot or {})
        snapshot["paused_from_status"] = job.workflow_status
        job.settings_snapshot = snapshot
        job.workflow_status = WorkflowStatus.PAUSED.value
        job.processing_outcome = ProcessingOutcome.IN_PROGRESS.value
        session.commit()
        session.refresh(job)
    try:
        from app.config import get_settings
        from app.services.cancellation import get_cancellation_registry

        get_cancellation_registry(get_settings().redis_url).request_pause(str(job_id))
    except Exception:  # noqa: BLE001
        pass
    return JobResponse(
        id=job.id,
        workflow_status=job.workflow_status,
        processing_outcome=job.processing_outcome,
        task_description=job.task_description,
        task_instructions=job.task_instructions,
    )


@router.post("/{job_id}/resume", response_model=JobResponse)
def resume_job(job_id: UUID, session: Session = Depends(get_sync_session)) -> JobResponse:
    """Возобновляет задачу после паузы."""
    job = get_processing_job_or_404(session, job_id)
    if job.workflow_status != WorkflowStatus.PAUSED.value:
        from app.errors import AppError, ErrorCategory

        raise AppError(
            code="JOB_NOT_PAUSED",
            message="Задача не находится на паузе.",
            category=ErrorCategory.BUSINESS_VALIDATION,
            http_status=409,
            retryable=False,
        )
    try:
        from app.config import get_settings
        from app.services.cancellation import get_cancellation_registry

        get_cancellation_registry(get_settings().redis_url).clear_all(str(job_id))
    except Exception:  # noqa: BLE001
        pass
    snapshot = dict(job.settings_snapshot or {})
    target_status = str(snapshot.pop("paused_from_status", WorkflowStatus.GENERATING_CARDS.value))
    paused_doc_id = snapshot.pop("paused_document_id", None)
    job.settings_snapshot = snapshot
    job.workflow_status = target_status
    job.processing_outcome = ProcessingOutcome.IN_PROGRESS.value
    session.commit()
    session.refresh(job)
    if target_status in {WorkflowStatus.GENERATING_CARDS.value, WorkflowStatus.MATCHING.value}:
        doc_id = paused_doc_id
        if not doc_id:
            from app.models import SourceDocument

            first_doc = session.execute(
                select(SourceDocument.id).where(SourceDocument.processing_job_id == job_id).limit(1)
            ).scalar_one_or_none()
            doc_id = str(first_doc) if first_doc is not None else None
        if doc_id:
            try:
                from app.workers.tasks import resume_card_generation_stage

                resume_card_generation_stage.apply_async(args=[str(job_id), doc_id])
            except Exception:  # noqa: BLE001
                pass
    return JobResponse(
        id=job.id,
        workflow_status=job.workflow_status,
        processing_outcome=job.processing_outcome,
        task_description=job.task_description,
        task_instructions=job.task_instructions,
    )


@router.post("/{job_id}/stop", response_model=JobResponse)
def stop_job(job_id: UUID, session: Session = Depends(get_sync_session)) -> JobResponse:
    """Полностью останавливает процесс обработки, сохраняя уже созданные карточки для проверки."""
    job = get_processing_job_or_404(session, job_id)
    if job.workflow_status not in _ACTIVE_PROCESS_STATUSES:
        from app.errors import AppError, ErrorCategory

        raise AppError(
            code="JOB_NOT_STOPPABLE",
            message="Обработка уже завершена.",
            category=ErrorCategory.BUSINESS_VALIDATION,
            http_status=409,
            retryable=False,
        )
    try:
        from app.config import get_settings
        from app.services.cancellation import get_cancellation_registry

        get_cancellation_registry(get_settings().redis_url).request_stop(str(job_id))
    except Exception:  # noqa: BLE001
        pass
    from sqlalchemy import func

    from app.models import ProductCard

    cards_count = int(
        session.execute(select(func.count(ProductCard.id)).where(ProductCard.processing_job_id == job_id)).scalar_one()
        or 0
    )
    if cards_count > 0:
        job.workflow_status = WorkflowStatus.READY_FOR_REVIEW.value
        job.processing_outcome = ProcessingOutcome.COMPLETED_WITH_ERRORS.value
    else:
        job.workflow_status = WorkflowStatus.CANCELLED.value
        job.processing_outcome = ProcessingOutcome.CANCELLED.value
    session.commit()
    session.refresh(job)
    return JobResponse(
        id=job.id,
        workflow_status=job.workflow_status,
        processing_outcome=job.processing_outcome,
        task_description=job.task_description,
        task_instructions=job.task_instructions,
    )


@router.post("/{job_id}/cancel", response_model=JobResponse)
def cancel_job(job_id: UUID, session: Session = Depends(get_sync_session)) -> JobResponse:
    """Отменяет обработку задачи и останавливает дальнейшее выполнение."""
    job = get_processing_job_or_404(session, job_id)
    if job.workflow_status != WorkflowStatus.CANCELLED.value:
        result = session.execute(
            update(ProcessingJob)
            .where(
                ProcessingJob.id == job_id,
                ProcessingJob.workflow_status.in_(_ACTIVE_PROCESS_STATUSES),
            )
            .values(
                workflow_status=WorkflowStatus.CANCELLED.value, processing_outcome=ProcessingOutcome.CANCELLED.value
            )
            .returning(ProcessingJob.id)
        )
        if result.scalar_one_or_none() is None:
            from app.errors import AppError, ErrorCategory

            raise AppError(
                code="JOB_NOT_CANCELLABLE",
                message="Обработка уже завершена.",
                category=ErrorCategory.BUSINESS_VALIDATION,
                http_status=409,
                retryable=False,
            )
        session.commit()
        session.refresh(job)
    try:
        from app.config import get_settings
        from app.services.cancellation import get_cancellation_registry

        get_cancellation_registry(get_settings().redis_url).request_cancel(str(job_id))
    except Exception:  # noqa: BLE001
        pass
    return JobResponse(
        id=job.id,
        workflow_status=job.workflow_status,
        processing_outcome=job.processing_outcome,
        task_description=job.task_description,
        task_instructions=job.task_instructions,
    )


@router.get("/{job_id}/progress", response_model=JobProgressResponse)
def get_job_progress(job_id: UUID, session: Session = Depends(get_sync_session)) -> JobProgressResponse:
    """Сводка этапов, карточек и уточнений задачи для опроса (polling) прогресса."""
    job = get_processing_job_or_404(session, job_id)
    snapshot = build_job_progress(session, job)
    return JobProgressResponse(
        job_id=snapshot.job_id,
        workflow_status=snapshot.workflow_status,
        processing_outcome=snapshot.processing_outcome,
        stages_total=snapshot.stages_total,
        stages_succeeded=snapshot.stages_succeeded,
        stages_failed=snapshot.stages_failed,
        stages_running=snapshot.stages_running,
        percent=snapshot.percent,
        cards_total=snapshot.cards_total,
        cards_approved=snapshot.cards_approved,
        open_clarifications=snapshot.open_clarifications,
        current_clarification_id=snapshot.current_clarification_id,
        is_terminal=snapshot.is_terminal,
        ai_provider_rounds=snapshot.ai_provider_rounds,
        cards_expected=snapshot.cards_expected,
        current_stage=snapshot.current_stage,
        files_done=snapshot.files_done,
        files_total=snapshot.files_total,
        file_round=snapshot.file_round,
        max_file_rounds=snapshot.max_file_rounds,
        retry_files_done=snapshot.retry_files_done,
        retry_files_total=snapshot.retry_files_total,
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
    job = get_processing_job_or_404(session, job_id)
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
