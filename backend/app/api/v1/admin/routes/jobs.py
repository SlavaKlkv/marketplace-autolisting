"""Список задач и диагностика задачи."""

from __future__ import annotations

from uuid import UUID

from fastapi import Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.admin import queries
from app.api.v1.admin.router import router
from app.api.v1.admin.schemas import AdminJobRow, JobDetail, issue_out, job_row, stage_out
from app.api.v1.job_access import get_processing_job_or_404
from app.deps import get_sync_session
from app.models import ProcessingIssue, ProcessingJob
from app.schemas.enums import ProcessingOutcome, WorkflowStatus
from app.services.stage_runs import load_stage_runs


@router.get("/jobs", response_model=list[AdminJobRow])
def list_jobs(
    workflow_status: WorkflowStatus | None = None,
    processing_outcome: ProcessingOutcome | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    session: Session = Depends(get_sync_session),
) -> list[AdminJobRow]:
    """Список задач с фильтрами по независимым статусам workflow и результата обработки."""
    stmt = select(ProcessingJob)
    if workflow_status is not None:
        stmt = stmt.where(ProcessingJob.workflow_status == workflow_status.value)
    if processing_outcome is not None:
        stmt = stmt.where(ProcessingJob.processing_outcome == processing_outcome.value)
    rows = session.execute(stmt.order_by(ProcessingJob.created_at.desc(), ProcessingJob.id).limit(limit).offset(offset))
    return [job_row(job) for job in rows.scalars()]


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
