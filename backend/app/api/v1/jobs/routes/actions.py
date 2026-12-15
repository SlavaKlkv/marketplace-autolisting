"""Действия пользователя при особых состояниях workflow (повторы файлов, выбор AI)."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.v1.job_access import get_processing_job_or_404
from app.api.v1.jobs.schemas import AIDecisionRequest, JobResponse, job_response
from app.deps import get_sync_session
from app.models import ProcessingJob
from app.schemas.enums import WorkflowStatus
from app.services.job_finalize import enqueue_job_finalize_products
from app.services.job_uploads import confirm_job_uploads
from app.services.outbox import enqueue_outbox_event

router = APIRouter(prefix="/jobs", tags=["jobs"])


@router.post("/{job_id}/confirm-uploads", response_model=JobResponse)
def confirm_uploads(job_id: UUID, session: Session = Depends(get_sync_session)) -> JobResponse:
    """Сообщает, что клиент закончил аплоад: expected_files = факт, без ожидания «призраков»."""
    job = session.get(ProcessingJob, job_id, with_for_update=True)
    if job is None:
        get_processing_job_or_404(session, job_id)
        raise AssertionError("unreachable")
    confirm_job_uploads(session, job)
    session.commit()
    session.refresh(job)
    return job_response(job)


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
    enqueue_job_finalize_products(session, job)
    session.commit()
    return job_response(job)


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
    # Не PROCESSING: UI мапит его на этап 1 («извлечение»), хотя идёт card_content.
    job.workflow_status = WorkflowStatus.GENERATING_CARDS.value
    for document_id in pending:
        enqueue_outbox_event(
            session,
            event_type="job.resume_card_generation",
            idempotency_key=f"job.ai_resume:{job_id}:{document_id}:{snapshot['ai_provider_rounds']}",
            payload={"processing_job_id": str(job_id), "source_document_id": document_id},
            processing_job_id=job_id,
        )
    session.commit()
    return job_response(job)
