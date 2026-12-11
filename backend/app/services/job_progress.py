"""Сводка прогресса ProcessingJob для polling в Mini App."""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import ProcessingJob, ProcessingStageRun, ProductCard, SourceDocument, UserClarification
from app.schemas.enums import StageRunStatus, WorkflowStatus
from app.services.stage_runs import load_latest_stage_attempts

_TERMINAL_WORKFLOW = frozenset({WorkflowStatus.DONE.value, WorkflowStatus.FAILED.value, WorkflowStatus.CANCELLED.value})
_STAGE_DONE = frozenset({StageRunStatus.SUCCEEDED.value, StageRunStatus.SKIPPED.value})
_CANONICAL_STAGE_WEIGHTS: dict[str, int] = {
    "source_parse": 10,
    "catalog_extract": 45,
    "product_structuring": 10,
    "card_content": 35,
}
_CANONICAL_DEFAULT_RUNNING = 0.0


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
    ai_provider_rounds: int
    cards_expected: int
    current_stage: str | None


def _stage_fraction(run: ProcessingStageRun, *, default_running: float) -> float:
    """Доля завершения отдельного этапа с учётом счётчиков в checkpoint."""
    if run.status in _STAGE_DONE:
        return 1.0
    if run.status not in {StageRunStatus.RUNNING.value, StageRunStatus.PAUSED.value}:
        return 0.0
    checkpoint = run.checkpoint if isinstance(run.checkpoint, dict) else {}
    done = checkpoint.get("items_done")
    total = checkpoint.get("items_total")
    if (
        isinstance(done, int)
        and isinstance(total, int)
        and not isinstance(done, bool)
        and not isinstance(total, bool)
        and total > 0
        and done >= 0
    ):
        # Финализация этапа — отдельная работа после последнего элемента.
        return min(1.0, done / (total + 1))
    return default_running


def _compute_percent(
    session: Session,
    job_id: UUID,
    latest: list[ProcessingStageRun],
) -> int:
    """Вычисляет процент выполнения: взвешенно для канонического пайплайна или по числу этапов."""
    if not latest:
        return 0
    canonical_runs = [run for run in latest if run.stage_name in _CANONICAL_STAGE_WEIGHTS]
    if canonical_runs:
        doc_count = int(
            session.execute(
                select(func.count()).select_from(SourceDocument).where(SourceDocument.processing_job_id == job_id)
            ).scalar_one()
        )
        distinct_docs = len({run.source_document_id for run in canonical_runs if run.source_document_id is not None})
        divisor = max(1, doc_count, distinct_docs)
        weighted_sum = sum(
            _CANONICAL_STAGE_WEIGHTS[run.stage_name] * _stage_fraction(run, default_running=_CANONICAL_DEFAULT_RUNNING)
            for run in canonical_runs
        )
        percent = min(100, max(0, int(weighted_sum / divisor)))
        return percent

    total_progress = sum(_stage_fraction(run, default_running=0.0) for run in latest)
    return min(100, max(0, round(100 * total_progress / len(latest))))


def build_job_progress(session: Session, job: ProcessingJob) -> JobProgressSnapshot:
    """Считает прогресс без полной загрузки clarifications и с одной сверткой stage runs."""
    latest = load_latest_stage_attempts(session, job.id)
    statuses = [run.status for run in latest]
    total = len(statuses)
    finished = sum(1 for status in statuses if status in _STAGE_DONE)
    stages_running = sum(1 for status in statuses if status == StageRunStatus.RUNNING.value)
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
        stages_running=stages_running,
        percent=_compute_percent(session, job.id, latest),
        cards_total=cards_total,
        cards_approved=cards_approved,
        open_clarifications=open_clarifications,
        current_clarification_id=job.current_clarification_id,
        is_terminal=job.workflow_status in _TERMINAL_WORKFLOW,
        ai_provider_rounds=int((job.settings_snapshot or {}).get("ai_provider_rounds") or 0),
        cards_expected=max(
            cards_total,
            sum(
                int(run.checkpoint.get("items_total") or 0)
                for run in latest
                if run.stage_name == "card_content" and isinstance(run.checkpoint, dict)
            ),
        ),
        current_stage=next(
            (
                run.stage_name
                for run in latest
                if run.status in {StageRunStatus.RUNNING.value, StageRunStatus.PAUSED.value}
            ),
            None,
        ),
    )
