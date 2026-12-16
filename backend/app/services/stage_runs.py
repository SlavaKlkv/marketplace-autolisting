"""Выборка и свертка попыток ProcessingStageRun."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import ProcessingStageRun


def latest_stage_attempts(runs: list[ProcessingStageRun]) -> list[ProcessingStageRun]:
    """Последняя попытка для каждой области (этап + документ + страница)."""
    latest: dict[tuple[str, str, str], ProcessingStageRun] = {}
    for run in runs:
        key = (run.stage_name, str(run.source_document_id), str(run.page_id))
        if key not in latest or (run.attempt, run.created_at) >= (latest[key].attempt, latest[key].created_at):
            latest[key] = run
    return list(latest.values())


def load_stage_runs(session: Session, job_id: UUID) -> list[ProcessingStageRun]:
    """Все попытки этапов задачи в стабильном порядке."""
    return list(
        session.execute(
            select(ProcessingStageRun)
            .where(ProcessingStageRun.processing_job_id == job_id)
            .order_by(ProcessingStageRun.created_at, ProcessingStageRun.stage_name, ProcessingStageRun.attempt)
        ).scalars()
    )


def load_latest_stage_attempts(session: Session, job_id: UUID) -> list[ProcessingStageRun]:
    """Последние попытки этапов задачи без загрузки полной истории."""
    ranked = (
        select(
            ProcessingStageRun.id.label("run_id"),
            func.row_number()
            .over(
                partition_by=[
                    ProcessingStageRun.stage_name,
                    ProcessingStageRun.source_document_id,
                    ProcessingStageRun.page_id,
                ],
                order_by=[ProcessingStageRun.attempt.desc(), ProcessingStageRun.created_at.desc()],
            )
            .label("rn"),
        )
        .where(ProcessingStageRun.processing_job_id == job_id)
        .subquery()
    )
    return list(
        session.execute(
            select(ProcessingStageRun)
            .join(ranked, ProcessingStageRun.id == ranked.c.run_id)
            .where(ranked.c.rn == 1)
            .order_by(ProcessingStageRun.created_at, ProcessingStageRun.stage_name, ProcessingStageRun.attempt)
        ).scalars()
    )
