"""Возобновление генерации карточек после паузы или решения по AI."""

from __future__ import annotations

from uuid import UUID

from celery.exceptions import SoftTimeLimitExceeded

from app.config import get_settings
from app.logging_config import get_logger
from app.models import ProcessingJob
from app.providers.text_router import ProviderCycleExhausted
from app.schemas.enums import ProcessingOutcome, WorkflowStatus
from app.services.cancellation import OperationCancelledError, OperationPausedError, OperationStoppedError
from app.services.job_pipeline.cards import generate_cards_for_job
from app.workers.stages.helpers import (
    _finalize_interrupted_job,
    _pause_for_ai_decision,
    _pause_job_for_user,
    _running_card_content,
)
from app.workers.worker_db import get_worker_sync_session_factory

logger = get_logger(__name__)

_RESUME_DONE_STATUSES = frozenset(
    {
        WorkflowStatus.READY_FOR_REVIEW.value,
        WorkflowStatus.DONE.value,
        WorkflowStatus.FAILED.value,
        WorkflowStatus.CANCELLED.value,
    }
)


def run_resume_card_generation_stage(
    job_id: str, document_id: str, *, expected_ai_round: int | None = None
) -> dict[str, str]:
    """Продолжает генерацию оставшихся карточек после решения пользователя."""
    settings = get_settings()
    _, session_factory = get_worker_sync_session_factory()
    with session_factory() as session:
        session.info["processing_job_id"] = UUID(job_id)
        job = session.get(ProcessingJob, UUID(job_id))
        if job is None or job.workflow_status == WorkflowStatus.CANCELLED.value:
            return {"status": "cancelled", "job_id": job_id, "document_id": document_id}
        if job.workflow_status in _RESUME_DONE_STATUSES:
            return {"status": "superseded", "job_id": job_id, "document_id": document_id}
        if _running_card_content(session, UUID(job_id)) is not None:
            logger.info("resume_card_generation_skipped_already_running", job_id=job_id)
            return {"status": "already_running", "job_id": job_id, "document_id": document_id}
        if expected_ai_round is not None:
            if (
                job.workflow_status != WorkflowStatus.AWAITING_AI_DECISION.value
                or int((job.settings_snapshot or {}).get("ai_provider_rounds") or 0) != expected_ai_round
                or (job.settings_snapshot or {}).get("card_generation_mode") == "deterministic"
            ):
                return {"status": "superseded", "job_id": job_id, "document_id": document_id}
            job.workflow_status = WorkflowStatus.GENERATING_CARDS.value
            session.commit()
        try:
            cards = generate_cards_for_job(
                session,
                settings,
                job=job,
                document_id=UUID(document_id),
                input_fp="ai_decision_resume",
                max_cards=settings.pipeline_max_cards,
                commit_progress=True,
            )
        except ProviderCycleExhausted:
            _pause_for_ai_decision(session, job_id=UUID(job_id), document_id=UUID(document_id))
            return {"status": "awaiting_ai_decision", "job_id": job_id, "document_id": document_id}
        except OperationPausedError:
            return _pause_job_for_user(session, job=job, document_id=UUID(document_id))
        except OperationStoppedError:
            return _finalize_interrupted_job(
                session,
                job=job,
                reason_code="STOPPED_BY_USER",
                reason_message="Обработка остановлена пользователем; готовые карточки сохранены.",
                cancel_if_empty=True,
            )
        except OperationCancelledError:
            job.workflow_status = WorkflowStatus.CANCELLED.value
            job.processing_outcome = ProcessingOutcome.CANCELLED.value
            session.commit()
            return {"status": "cancelled", "job_id": job_id, "document_id": document_id}
        except SoftTimeLimitExceeded:
            logger.warning("resume_card_generation_soft_time_limit", job_id=job_id)
            return _finalize_interrupted_job(
                session,
                job=job,
                reason_code="SOFT_TIME_LIMIT_EXCEEDED",
                reason_message="Превышен лимит времени воркера; уже созданные карточки доступны для проверки.",
            )
        session.refresh(job)
        if job.workflow_status != WorkflowStatus.AWAITING_AI_DECISION.value:
            job.workflow_status = WorkflowStatus.READY_FOR_REVIEW.value
            job.processing_outcome = (
                ProcessingOutcome.COMPLETED_WITH_ERRORS.value
                if (job.settings_snapshot or {}).get("failed_documents")
                or (job.settings_snapshot or {}).get("missing_uploads")
                else ProcessingOutcome.COMPLETED.value
            )
        session.commit()
        return {"status": "completed", "job_id": job_id, "document_id": document_id, "cards": str(cards)}
