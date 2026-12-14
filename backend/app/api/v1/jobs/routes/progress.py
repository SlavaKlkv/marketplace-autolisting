"""Прогресс обработки и отчёт качества задачи."""

from __future__ import annotations

from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.v1.job_access import get_processing_job_or_404
from app.api.v1.jobs.schemas import JobProgressResponse, QualityReportResponse
from app.deps import get_sync_session
from app.services.job_progress import build_job_progress
from app.services.quality_report import build_quality_report, compute_quality_metrics

router = APIRouter(prefix="/jobs", tags=["jobs"])


@router.get("/{job_id}/progress", response_model=JobProgressResponse)
def get_job_progress(job_id: UUID, session: Session = Depends(get_sync_session)) -> JobProgressResponse:
    """Сводка этапов, карточек и уточнений задачи для опроса (polling) прогресса."""
    job = get_processing_job_or_404(session, job_id)
    snapshot = build_job_progress(session, job)
    return JobProgressResponse(
        job_id=snapshot.job_id,
        workflow_status=snapshot.workflow_status,
        processing_outcome=snapshot.processing_outcome,
        stages_total=snapshot.stages_total,
        stages_succeeded=snapshot.stages_succeeded,
        stages_failed=snapshot.stages_failed,
        stages_running=snapshot.stages_running,
        percent=snapshot.percent,
        cards_total=snapshot.cards_total,
        cards_approved=snapshot.cards_approved,
        open_clarifications=snapshot.open_clarifications,
        current_clarification_id=snapshot.current_clarification_id,
        is_terminal=snapshot.is_terminal,
        ai_provider_rounds=snapshot.ai_provider_rounds,
        cards_expected=snapshot.cards_expected,
        current_stage=snapshot.current_stage,
        files_done=snapshot.files_done,
        files_total=snapshot.files_total,
        file_round=snapshot.file_round,
        max_file_rounds=snapshot.max_file_rounds,
        retry_files_done=snapshot.retry_files_done,
        retry_files_total=snapshot.retry_files_total,
    )


@router.get("/{job_id}/quality-report", response_model=QualityReportResponse)
def get_quality_report(
    job_id: UUID,
    persist: bool = False,
    session: Session = Depends(get_sync_session),
) -> QualityReportResponse:
    """Считает отчёт качества по задаче; `persist=true` сохраняет его в `processing_quality_reports`."""
    job = get_processing_job_or_404(session, job_id)
    if persist:
        report = build_quality_report(session, job_id)
        session.commit()
        return QualityReportResponse(
            job_id=job_id,
            persisted=True,
            approved_cards_count=report.approved_cards_count,
            ai_cost_actual=report.ai_cost_actual,
            ai_cost_estimated=report.ai_cost_estimated,
            ai_cost_unknown=report.ai_cost_unknown,
            ai_cost_currency=report.ai_cost_currency,
            metrics=report.metrics,
        )
    metrics = compute_quality_metrics(session, job_id)
    cost = metrics["ai"]["cost"]
    return QualityReportResponse(
        job_id=job_id,
        persisted=False,
        approved_cards_count=int(metrics["cards"]["approved"]),
        ai_cost_actual=Decimal(cost["actual"]) if cost["actual_calls"] else None,
        ai_cost_estimated=Decimal(cost["estimated"]) if cost["estimated_calls"] else None,
        ai_cost_unknown=bool(cost["unknown"]),
        ai_cost_currency=job.ai_budget_currency,
        metrics=metrics,
    )
