"""Гонка pause/resume во время finalize не должна стартовать второй card_content."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from unittest.mock import patch

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.models import ProcessingJob, ProcessingStageRun, SourceDocument
from app.schemas.enums import StageRunStatus, WorkflowStatus
from app.services.job_pipeline.cards import generate_cards_for_job
from app.workers.stages.resume import run_resume_card_generation_stage


def test_resume_stage_superseded_when_job_already_ready(
    session: Session, make_job_and_doc: Callable[..., tuple[ProcessingJob, SourceDocument]]
) -> None:
    """Поздний resume после READY_FOR_REVIEW не запускает генерацию."""
    job, document = make_job_and_doc()
    job.workflow_status = WorkflowStatus.READY_FOR_REVIEW.value
    session.commit()

    @contextmanager
    def factory() -> Iterator[Session]:
        yield session

    with patch(
        "app.workers.stages.resume.get_worker_sync_session_factory",
        return_value=(None, factory),
    ):
        result = run_resume_card_generation_stage(str(job.id), str(document.id))
    assert result["status"] == "superseded"


def test_resume_stage_skips_when_card_content_already_running(
    session: Session, make_job_and_doc: Callable[..., tuple[ProcessingJob, SourceDocument]]
) -> None:
    """Параллельный resume при живом RUNNING card_content сразу выходит."""
    job, document = make_job_and_doc()
    job.workflow_status = WorkflowStatus.GENERATING_CARDS.value
    session.add(
        ProcessingStageRun(
            processing_job_id=job.id,
            source_document_id=document.id,
            stage_name="card_content",
            status=StageRunStatus.RUNNING.value,
            attempt=1,
            checkpoint={"items_done": 0, "items_total": 1, "cards": 0},
            started_at=datetime.now(UTC),
        )
    )
    session.commit()

    @contextmanager
    def factory() -> Iterator[Session]:
        yield session

    with patch(
        "app.workers.stages.resume.get_worker_sync_session_factory",
        return_value=(None, factory),
    ):
        result = run_resume_card_generation_stage(str(job.id), str(document.id))
    assert result["status"] == "already_running"


def test_generate_cards_skips_when_running_stage_exists(
    session: Session,
    make_job_and_doc: Callable[..., tuple[ProcessingJob, SourceDocument]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Второй generate при уже RUNNING card_content сразу выходит без новой стадии."""
    job, document = make_job_and_doc()
    session.add(
        ProcessingStageRun(
            processing_job_id=job.id,
            source_document_id=document.id,
            stage_name="card_content",
            status=StageRunStatus.RUNNING.value,
            attempt=1,
            checkpoint={"items_done": 0, "items_total": 1, "cards": 3},
            started_at=datetime.now(UTC),
        )
    )
    session.commit()

    def _fail_start(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("start_stage must not be called when RUNNING exists")

    monkeypatch.setattr("app.services.job_pipeline.cards.start_stage", _fail_start)
    settings = Settings(_env_file=None, pipeline_max_cards=10)  # type: ignore[call-arg]
    created = generate_cards_for_job(
        session,
        settings,
        job=job,
        document_id=document.id,
        input_fp="test",
        max_cards=10,
        commit_progress=False,
    )
    assert created == 3


def test_generate_cards_ignores_stale_running_stage(
    session: Session,
    make_job_and_doc: Callable[..., tuple[ProcessingJob, SourceDocument]],
) -> None:
    """Осиротевший RUNNING после таймаута воркера не блокирует генерацию оставшихся карточек."""
    job, document = make_job_and_doc()
    stale_run = ProcessingStageRun(
        processing_job_id=job.id,
        source_document_id=document.id,
        stage_name="card_content",
        status=StageRunStatus.RUNNING.value,
        attempt=1,
        checkpoint={"items_done": 32, "items_total": 114, "cards": 32},
        started_at=datetime.now(UTC) - timedelta(hours=2),
    )
    session.add(stale_run)
    session.commit()
    session.flush()
    stale_run.updated_at = datetime.now(UTC) - timedelta(hours=2)
    session.commit()
    stale_id = stale_run.id

    settings = Settings(_env_file=None, pipeline_max_cards=10)  # type: ignore[call-arg]
    created = generate_cards_for_job(
        session,
        settings,
        job=job,
        document_id=document.id,
        input_fp="test",
        max_cards=10,
        commit_progress=False,
    )
    assert created == 0
    runs = list(
        session.execute(
            select(ProcessingStageRun).where(
                ProcessingStageRun.processing_job_id == job.id,
                ProcessingStageRun.stage_name == "card_content",
            )
        ).scalars()
    )
    # Генерация пошла заново: рядом со stale-попыткой появилась новая (SUCCEEDED),
    # а не вернулся старый чекпоинт «уже идёт» с 32 карточками.
    assert len(runs) == 2
    assert any(run.id != stale_id and run.status == StageRunStatus.SUCCEEDED.value for run in runs)
    assert all(run.status != StageRunStatus.RUNNING.value for run in runs)
