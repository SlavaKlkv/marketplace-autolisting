"""Остановка пайплайна после отмены задачи пользователем."""

from __future__ import annotations

from decimal import Decimal

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.models import Base, ProcessingJob
from app.services.job_pipeline.stages import JobCancelled, commit_if_enabled


def test_cancelled_job_rolls_back_pending_pipeline_changes() -> None:
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        job = ProcessingJob(workflow_status="PROCESSING", processing_outcome="IN_PROGRESS", max_ai_budget=Decimal("5"))
        session.add(job)
        session.commit()
        job_id = job.id

    with Session(engine) as cancelling:
        cancelling.get(ProcessingJob, job_id).workflow_status = "CANCELLED"  # type: ignore[union-attr]
        cancelling.commit()

    with Session(engine) as worker:
        worker.info["processing_job_id"] = job_id
        pending = worker.get(ProcessingJob, job_id)
        assert pending is not None
        pending.task_description = "must not be saved"
        with pytest.raises(JobCancelled):
            commit_if_enabled(worker, True)

    with Session(engine) as verify:
        persisted = verify.get(ProcessingJob, job_id)
        assert persisted is not None
        assert persisted.workflow_status == "CANCELLED"
        assert persisted.task_description is None
    engine.dispose()
