"""Пересчёт workflow_status задачи по актуальным карточкам."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import ProcessingJob, ProductCard
from app.schemas.enums import ApprovalStatus, WorkflowStatus
from app.services.card_versioning.types import REVIEWABLE_WORKFLOW


def refresh_job_review_status(session: Session, processing_job_id: UUID) -> str | None:
    """Пересчитывает workflow_status задачи по актуальным карточкам (только на этапе согласования)."""
    job = session.get(ProcessingJob, processing_job_id)
    if job is None or job.workflow_status not in REVIEWABLE_WORKFLOW:
        return None
    statuses = list(
        session.execute(
            select(ProductCard.approval_status).where(
                ProductCard.processing_job_id == processing_job_id, ProductCard.is_latest.is_(True)
            )
        ).scalars()
    )
    approved = sum(1 for status in statuses if status == ApprovalStatus.APPROVED.value)
    if statuses and approved == len(statuses):
        job.workflow_status = WorkflowStatus.APPROVED.value
    elif approved:
        job.workflow_status = WorkflowStatus.PARTIALLY_APPROVED.value
    else:
        job.workflow_status = WorkflowStatus.READY_FOR_REVIEW.value
    session.flush()
    return job.workflow_status
