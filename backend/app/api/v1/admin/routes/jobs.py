"""Список задач, диагностика задачи и восстановление из архива."""

from __future__ import annotations

from typing import Literal
from uuid import UUID

from fastapi import Depends, HTTPException, Query
from sqlalchemy import ColumnElement, func, select
from sqlalchemy.orm import Session

from app.api.v1.admin import queries
from app.api.v1.admin.router import router
from app.api.v1.admin.schemas import AdminJobPage, AdminJobRow, JobDetail, issue_out, job_row, stage_out
from app.api.v1.job_access import get_processing_job_or_404
from app.api.v1.stage5_deps import audit, require_admin
from app.deps import get_sync_session
from app.models import ProcessingIssue, ProcessingJob
from app.schemas.enums import ProcessingOutcome, WorkflowStatus
from app.services.job_retention import restore_job
from app.services.stage_runs import load_stage_runs

# Сортировка по колонкам с индексом/низкой кардинальностью: `id` как tie-breaker для стабильных страниц.
_SORT_COLUMNS = {
    "created_at": ProcessingJob.created_at,
    "updated_at": ProcessingJob.updated_at,
    "archived_at": ProcessingJob.archived_at,
    "workflow_status": ProcessingJob.workflow_status,
    "processing_outcome": ProcessingJob.processing_outcome,
}


def _parse_workflow_statuses(raw: str | None) -> list[WorkflowStatus] | None:
    """Разбирает `workflow_status`: одиночное значение или список через запятую (группа UI-статусов)."""
    if raw is None or not raw.strip():
        return None
    values: list[WorkflowStatus] = []
    for part in raw.split(","):
        key = part.strip()
        if not key:
            continue
        try:
            values.append(WorkflowStatus(key))
        except ValueError:
            raise HTTPException(status_code=422, detail=f"Неизвестный workflow_status: {key}") from None
    return values or None


@router.get("/jobs", response_model=AdminJobPage)
def list_jobs(
    workflow_status: str | None = None,
    processing_outcome: ProcessingOutcome | None = None,
    archived: Literal["exclude", "only", "all"] = Query(default="exclude"),
    sort: Literal["created_at", "updated_at", "archived_at", "workflow_status", "processing_outcome"] = "created_at",
    order: Literal["asc", "desc"] = "desc",
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    session: Session = Depends(get_sync_session),
) -> AdminJobPage:
    """Страница задач: фильтры по статусам/архиву, сортировка и `total` по той же выборке."""
    conditions: list[ColumnElement[bool]] = []
    workflow_statuses = _parse_workflow_statuses(workflow_status)
    if workflow_statuses:
        conditions.append(ProcessingJob.workflow_status.in_([value.value for value in workflow_statuses]))
    if processing_outcome is not None:
        conditions.append(ProcessingJob.processing_outcome == processing_outcome.value)
    if archived == "exclude":
        conditions.append(ProcessingJob.archived_at.is_(None))
    elif archived == "only":
        conditions.append(ProcessingJob.archived_at.is_not(None))

    base = select(ProcessingJob)
    if conditions:
        base = base.where(*conditions)

    total = int(session.execute(select(func.count()).select_from(base.subquery())).scalar_one() or 0)
    column = _SORT_COLUMNS[sort]
    direction = column.asc() if order == "asc" else column.desc()
    rows = session.execute(base.order_by(direction, ProcessingJob.id.asc()).limit(limit).offset(offset))
    return AdminJobPage(items=[job_row(job) for job in rows.scalars()], total=total)


@router.get("/jobs/{job_id}", response_model=JobDetail)
def job_detail(job_id: UUID, session: Session = Depends(get_sync_session)) -> JobDetail:
    """Диагностика задачи: счётчики сущностей, этапы (все попытки) и проблемы."""
    job = get_processing_job_or_404(session, job_id)
    issues = list(
        session.execute(
            select(ProcessingIssue)
            .where(ProcessingIssue.processing_job_id == job_id)
            .order_by(ProcessingIssue.created_at)
        ).scalars()
    )
    counts, ai_usage_calls = queries.load_job_detail_counts(session, job_id, issues_count=len(issues))
    ai_models = queries.load_job_ai_models(session, job_id)
    runs = load_stage_runs(session, job_id)
    return JobDetail(
        job=job_row(job),
        task_description=job.task_description,
        counts=counts,
        ai_usage_calls=ai_usage_calls,
        ai_models=ai_models,
        stages=[stage_out(run) for run in runs],
        issues=[issue_out(issue) for issue in issues],
    )


@router.post("/jobs/{job_id}/restore", response_model=AdminJobRow)
def restore_archived_job(
    job_id: UUID,
    session: Session = Depends(get_sync_session),
    actor: str = Depends(require_admin),
) -> AdminJobRow:
    """Снимает `archived_at`: задача возвращается в основной список и снова доступна для действий."""
    job = get_processing_job_or_404(session, job_id)
    restored = restore_job(session, job.id)
    session.refresh(job)
    if restored:
        audit(actor, "restore_job", job_id=str(job_id))
    return job_row(job)
