"""Пауза генерации при недоступности AI-моделей."""

from __future__ import annotations

from collections.abc import Callable

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import ProcessingJob, ProcessingStageRun, SourceDocument
from app.services.job_progress import build_job_progress
from app.services.stage_runs import latest_stage_attempts
from app.workers.tasks import _pause_for_ai_decision


def test_pause_records_round_and_latest_stage(
    session: Session, make_job_and_doc: Callable[..., tuple[ProcessingJob, SourceDocument]]
) -> None:
    """Пауза сохраняет прогресс и повторный запуск с тем же attempt становится актуальным."""
    job, document = make_job_and_doc()
    first = ProcessingStageRun(
        processing_job_id=job.id,
        source_document_id=document.id,
        stage_name="card_content",
        status="RUNNING",
        checkpoint={"items_done": 1, "items_total": 3},
    )
    session.add(first)
    session.commit()
    _pause_for_ai_decision(session, job_id=job.id, document_id=document.id)
    session.refresh(job)
    session.refresh(first)
    assert job.workflow_status == "AWAITING_AI_DECISION"
    assert job.settings_snapshot["ai_provider_rounds"] == 1
    assert job.settings_snapshot["ai_pending_documents"] == [str(document.id)]
    assert first.status == "PAUSED"
    assert build_job_progress(session, job).percent < 100

    resumed = ProcessingStageRun(
        processing_job_id=job.id,
        source_document_id=document.id,
        stage_name="card_content",
        status="SUCCEEDED",
        checkpoint={"items_done": 2, "items_total": 2},
    )
    session.add(resumed)
    session.flush()
    runs = list(session.execute(select(ProcessingStageRun).order_by(ProcessingStageRun.created_at)).scalars())
    assert latest_stage_attempts(runs) == [resumed]
