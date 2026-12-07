"""Сохранение ProcessingQualityReport (идемпотентный upsert)."""

from __future__ import annotations

from decimal import Decimal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import ProcessingQualityReport
from app.services.quality.metrics import compute_quality_metrics_with_job


def build_quality_report(session: Session, processing_job_id: UUID) -> ProcessingQualityReport:
    """Считает метрики и сохраняет единственный отчёт задачи (идемпотентный upsert)."""
    metrics, _job = compute_quality_metrics_with_job(session, processing_job_id)
    cost = metrics["ai"]["cost"]
    report = session.execute(
        select(ProcessingQualityReport).where(ProcessingQualityReport.processing_job_id == processing_job_id)
    ).scalar_one_or_none()
    if report is None:
        report = ProcessingQualityReport(processing_job_id=processing_job_id)
        session.add(report)
    report.metrics = metrics
    report.ai_cost_actual = Decimal(cost["actual"]) if cost["actual_calls"] else None
    report.ai_cost_estimated = Decimal(cost["estimated"]) if cost["estimated_calls"] else None
    report.ai_cost_unknown = bool(cost["unknown"])
    report.ai_cost_currency = cost["currency"]
    report.approved_cards_count = int(metrics["cards"]["approved"])
    session.flush()
    return report
