"""Сводка прогресса ProcessingJob для polling в Mini App."""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import ProcessingJob, ProductCard, UserClarification
from app.schemas.enums import StageRunStatus, WorkflowStatus
from app.services.stage_runs import load_latest_stage_attempts

_TERMINAL_WORKFLOW = frozenset({WorkflowStatus.DONE.value, WorkflowStatus.FAILED.value})
_STAGE_DONE = frozenset({StageRunStatus.SUCCEEDED.value, StageRunStatus.SKIPPED.value})


@dataclass(slots=True, frozen=True)
class JobProgressSnapshot:
    """Агрегированные счётчики этапов, карточек и уточнений."""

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


def build_job_progress(session: Session, job: ProcessingJob) -> JobProgressSnapshot:
    """Считает прогресс без полной загрузки clarifications и с одной сверткой stage runs."""
    latest = load_latest_stage_attempts(session, job.id)
    statuses = [run.status for run in latest]
    total = len(statuses)
    finished = sum(1 for status in statuses if status in _STAGE_DONE)
    cards_total = int(
        session.execute(
            select(func.count())
            .select_from(ProductCard)
            .where(ProductCard.processing_job_id == job.id, ProductCard.is_latest.is_(True))
        ).scalar_one()
    )
    cards_approved = int(
        session.execute(
            select(func.count())
            .select_from(ProductCard)
            .where(
                ProductCard.processing_job_id == job.id,
                ProductCard.is_latest.is_(True),
                ProductCard.approval_status == "APPROVED",
            )
        ).scalar_one()
    )
    open_clarifications = int(
        session.execute(
            select(func.count())
            .select_from(UserClarification)
            .where(
                UserClarification.processing_job_id == job.id,
                UserClarification.status != "RESOLVED",
            )
        ).scalar_one()
    )
    return JobProgressSnapshot(
        job_id=job.id,
        workflow_status=job.workflow_status,
        processing_outcome=job.processing_outcome,
        stages_total=total,
        stages_succeeded=finished,
        stages_failed=sum(1 for status in statuses if status == StageRunStatus.FAILED.value),
        stages_running=sum(1 for status in statuses if status == StageRunStatus.RUNNING.value),
        percent=round(100 * finished / total) if total else 0,
        cards_total=cards_total,
        cards_approved=cards_approved,
        open_clarifications=open_clarifications,
        current_clarification_id=job.current_clarification_id,
        is_terminal=job.workflow_status in _TERMINAL_WORKFLOW,
    )
