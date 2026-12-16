"""Сводка прогресса ProcessingJob для polling в Mini App."""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import ProcessingJob, ProcessingStageRun, ProductCard, SourceDocument, UserClarification
from app.schemas.enums import StageRunStatus, WorkflowStatus
from app.services.stage_runs import load_latest_stage_attempts

_TERMINAL_WORKFLOW = frozenset(
    {
        WorkflowStatus.DONE.value,
        WorkflowStatus.FAILED.value,
        WorkflowStatus.CANCELLED.value,
        WorkflowStatus.READY_FOR_REVIEW.value,
    }
)
_STAGE_DONE = frozenset({StageRunStatus.SUCCEEDED.value, StageRunStatus.SKIPPED.value})
_STAGE_ACTIVE = frozenset({StageRunStatus.RUNNING.value, StageRunStatus.PAUSED.value})
_CANONICAL_STAGE_WEIGHTS: dict[str, int] = {
    "source_parse": 15,
    "catalog_extract": 70,
    "product_structuring": 15,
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
    files_done: int
    files_total: int
    file_round: int
    max_file_rounds: int
    retry_files_done: int
    retry_files_total: int


def completed_file_document_ids(runs: list[ProcessingStageRun]) -> set[str]:
    """Документы, на которых обработка файла уже закончилась.

    Успешное `product_structuring` без живого этапа — то же условие, при котором
    процент обработки файлов доходит до 100. По нему задача сразу переходит дальше,
    даже если список `finished_documents` ещё не успел записать все id.
    """
    active = {
        str(run.source_document_id)
        for run in runs
        if run.source_document_id is not None and run.status in _STAGE_ACTIVE
    }
    done = {
        str(run.source_document_id)
        for run in runs
        if run.source_document_id is not None and run.stage_name == "product_structuring" and run.status in _STAGE_DONE
    }
    return done - active


def _stage_fraction(run: ProcessingStageRun, *, default_running: float) -> float:
    """Доля завершения отдельного этапа с учётом счётчиков в checkpoint."""
    if run.status in _STAGE_DONE:
        return 1.0
    if run.status not in _STAGE_ACTIVE:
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
    job: ProcessingJob,
    latest: list[ProcessingStageRun],
) -> int:
    """Вычисляет процент выполнения: взвешенно для канонического пайплайна или по числу этапов."""
    if not latest:
        return 0
    if job.workflow_status == WorkflowStatus.RETRYING_FILES.value:
        snapshot = job.settings_snapshot or {}
        total = len(set(snapshot.get("round_target_documents") or []))
        done = len(set(snapshot.get("round_done_documents") or []))
        return min(100, round(100 * done / total)) if total else 0
    if job.workflow_status in {
        WorkflowStatus.MATCHING.value,
        WorkflowStatus.WEB_ENRICHMENT.value,
        WorkflowStatus.GENERATING_CARDS.value,
        WorkflowStatus.AWAITING_AI_DECISION.value,
        WorkflowStatus.READY_FOR_REVIEW.value,
    }:
        return 100
    canonical_runs = [run for run in latest if run.stage_name in _CANONICAL_STAGE_WEIGHTS]
    if canonical_runs:
        doc_count = int(
            session.execute(
                select(func.count()).select_from(SourceDocument).where(SourceDocument.processing_job_id == job.id)
            ).scalar_one()
        )
        distinct_docs = len({run.source_document_id for run in canonical_runs if run.source_document_id is not None})
        divisor = max(1, doc_count, distinct_docs, int((job.settings_snapshot or {}).get("expected_files") or 1))
        weighted_sum = sum(
            _CANONICAL_STAGE_WEIGHTS[run.stage_name] * _stage_fraction(run, default_running=_CANONICAL_DEFAULT_RUNNING)
            for run in canonical_runs
        )
        percent = min(100, max(0, int(weighted_sum / divisor)))
        return percent

    total_progress = sum(_stage_fraction(run, default_running=0.0) for run in latest)
    return min(100, max(0, round(100 * total_progress / len(latest))))


def _files_done(job: ProcessingJob, latest: list[ProcessingStageRun]) -> int:
    """Сколько файлов уже разобрано: список задачи плюс реально завершённые этапы."""
    snapshot = job.settings_snapshot or {}
    finished = set(snapshot.get("finished_documents") or [])
    on_first_round = (
        job.workflow_status == WorkflowStatus.PROCESSING.value and int(snapshot.get("file_round") or 1) == 1
    )
    if on_first_round:
        finished |= completed_file_document_ids(latest)
    return len(finished)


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
    card_runs = [run for run in latest if run.stage_name == "card_content" and isinstance(run.checkpoint, dict)]
    latest_card_run = max(card_runs, key=lambda run: run.created_at) if card_runs else None
    card_checkpoint = latest_card_run.checkpoint if latest_card_run is not None else {}
    cards_expected = max(
        cards_total,
        cards_total + int(card_checkpoint.get("items_total") or 0) - int(card_checkpoint.get("items_done") or 0),
    )
    return JobProgressSnapshot(
        job_id=job.id,
        workflow_status=job.workflow_status,
        processing_outcome=job.processing_outcome,
        stages_total=total,
        stages_succeeded=finished,
        stages_failed=sum(1 for status in statuses if status == StageRunStatus.FAILED.value),
        stages_running=stages_running,
        percent=_compute_percent(session, job, latest),
        cards_total=cards_total,
        cards_approved=cards_approved,
        open_clarifications=open_clarifications,
        current_clarification_id=job.current_clarification_id,
        is_terminal=job.workflow_status in _TERMINAL_WORKFLOW,
        ai_provider_rounds=int((job.settings_snapshot or {}).get("ai_provider_rounds") or 0),
        cards_expected=cards_expected,
        current_stage=next(
            (
                run.stage_name
                for run in latest
                if run.status in {StageRunStatus.RUNNING.value, StageRunStatus.PAUSED.value}
            ),
            None,
        ),
        files_done=_files_done(job, latest),
        files_total=int((job.settings_snapshot or {}).get("expected_files") or 1),
        file_round=int((job.settings_snapshot or {}).get("file_round") or 1),
        max_file_rounds=3,
        retry_files_done=len(set((job.settings_snapshot or {}).get("round_done_documents") or [])),
        retry_files_total=len(set((job.settings_snapshot or {}).get("round_target_documents") or [])),
    )
