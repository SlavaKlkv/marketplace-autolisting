"""Создание задачи, чтение статуса и жизненный цикл (пауза, стоп, отмена)."""

from __future__ import annotations

from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, Depends, Header
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.api.v1.job_access import get_processing_job_or_404
from app.api.v1.jobs.constants import ACTIVE_PROCESS_STATUSES, PAUSABLE_PROCESS_STATUSES
from app.api.v1.jobs.schemas import CreateJobRequest, JobResponse, UpdateInstructionsRequest, job_response
from app.api.v1.stage5_deps import is_ai_authorized
from app.config import Settings, get_settings
from app.deps import get_sync_session
from app.models import ProcessingJob, ProductCard, SourceDocument
from app.schemas.enums import ProcessingOutcome, WorkflowStatus
from app.workers.stages.helpers import _running_card_content

router = APIRouter(prefix="/jobs", tags=["jobs"])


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
    return job_response(job)


@router.get("/{job_id}", response_model=JobResponse)
def get_job(job_id: UUID, session: Session = Depends(get_sync_session)) -> JobResponse:
    """Возвращает задачу по идентификатору."""
    job = get_processing_job_or_404(session, job_id)
    return job_response(job)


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
    return job_response(job)


@router.post("/{job_id}/pause", response_model=JobResponse)
def pause_job(job_id: UUID, session: Session = Depends(get_sync_session)) -> JobResponse:
    """Ставит активную обработку задачи на паузу с возможностью возобновления."""
    from app.config import get_settings
    from app.services.cancellation import get_cancellation_registry

    try:
        get_cancellation_registry(get_settings().redis_url).request_pause(str(job_id))
    except Exception:  # noqa: BLE001
        pass

    job = get_processing_job_or_404(session, job_id)
    if job.workflow_status == WorkflowStatus.PAUSED.value:
        return job_response(job)
    if job.workflow_status not in PAUSABLE_PROCESS_STATUSES:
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
    return job_response(job)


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
    # Если finalize ещё держит RUNNING card_content (пауза не успела прервать LLM),
    # только снимаем флаги — второй generate даст дубль карточек и вечный RUNNING.
    if target_status in {WorkflowStatus.GENERATING_CARDS.value, WorkflowStatus.MATCHING.value}:
        if _running_card_content(session, job_id) is not None:
            return job_response(job)
        doc_id = paused_doc_id
        if not doc_id:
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
    return job_response(job)


@router.post("/{job_id}/stop", response_model=JobResponse)
def stop_job(job_id: UUID, session: Session = Depends(get_sync_session)) -> JobResponse:
    """Полностью останавливает процесс обработки, сохраняя уже созданные карточки для проверки."""
    from app.config import get_settings
    from app.services.cancellation import get_cancellation_registry

    try:
        get_cancellation_registry(get_settings().redis_url).request_stop(str(job_id))
    except Exception:  # noqa: BLE001
        pass

    job = get_processing_job_or_404(session, job_id)
    if job.workflow_status not in ACTIVE_PROCESS_STATUSES:
        from app.errors import AppError, ErrorCategory

        raise AppError(
            code="JOB_NOT_STOPPABLE",
            message="Обработка уже завершена.",
            category=ErrorCategory.BUSINESS_VALIDATION,
            http_status=409,
            retryable=False,
        )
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
    return job_response(job)


@router.post("/{job_id}/cancel", response_model=JobResponse)
def cancel_job(job_id: UUID, session: Session = Depends(get_sync_session)) -> JobResponse:
    """Отменяет обработку задачи и останавливает дальнейшее выполнение.

    Redis-флаг выставляется до UPDATE в БД: воркер может остановиться кооперативно,
    даже если строка задачи временно заблокирована длинным этапом (VLM/LLM).
    """
    from app.config import get_settings
    from app.services.cancellation import get_cancellation_registry

    try:
        get_cancellation_registry(get_settings().redis_url).request_cancel(str(job_id))
    except Exception:  # noqa: BLE001
        pass

    job = get_processing_job_or_404(session, job_id)
    if job.workflow_status == WorkflowStatus.CANCELLED.value:
        return job_response(job)

    bind = session.get_bind()
    if bind is not None and bind.dialect.name == "postgresql":
        from sqlalchemy import text

        session.execute(text("SET LOCAL lock_timeout = '1500ms'"))

    from sqlalchemy.exc import OperationalError

    try:
        result = session.execute(
            update(ProcessingJob)
            .where(
                ProcessingJob.id == job_id,
                ProcessingJob.workflow_status.in_(ACTIVE_PROCESS_STATUSES),
            )
            .values(
                workflow_status=WorkflowStatus.CANCELLED.value, processing_outcome=ProcessingOutcome.CANCELLED.value
            )
            .returning(ProcessingJob.id)
        )
        if result.scalar_one_or_none() is None:
            session.rollback()
            session.refresh(job)
            if job.workflow_status == WorkflowStatus.CANCELLED.value:
                return job_response(job)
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
        return job_response(job)
    except OperationalError:
        # Строка занята воркером — Redis уже выставлен; воркер допишет CANCELLED при выходе.
        # Отдаём CANCELLED в ответе, чтобы UI сразу разблокировался.
        session.rollback()
        return JobResponse(
            id=job.id,
            workflow_status=WorkflowStatus.CANCELLED.value,
            processing_outcome=ProcessingOutcome.CANCELLED.value,
            task_description=job.task_description,
            task_instructions=job.task_instructions,
        )
