"""Гонка pause/resume во время finalize не должна стартовать второй card_content."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
import sys
import time
from types import ModuleType
from unittest.mock import patch

import pytest
from sqlalchemy.orm import Session

from app.config import Settings
from app.models import ProcessingJob, ProcessingStageRun, SourceDocument
from app.schemas.enums import StageRunStatus, WorkflowStatus
from app.services.job_pipeline import image_segmentation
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


def test_rembg_timeout_returns_original(monkeypatch: pytest.MonkeyPatch) -> None:
    """Медленный rembg (скачивание весов) не блокирует пайплайн дольше таймаута."""
    monkeypatch.setattr(image_segmentation, "_REMBG_TIMEOUT_SECONDS", 0.05)

    def _slow_remove(_data: bytes) -> bytes:
        time.sleep(1.0)
        return b"cutout"

    fake = ModuleType("rembg")
    fake.remove = _slow_remove  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "rembg", fake)

    original = b"jpeg-bytes"
    result, cleaned = image_segmentation.clean_product_image(original, role="main")
    assert cleaned is False
    assert result == original
