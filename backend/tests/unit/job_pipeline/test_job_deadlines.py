"""Дедлайны задач: сутки на обработку и таймауты зависших стадий."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from unittest.mock import patch

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.models import OutboxEvent, ProcessingJob, SourceDocument
from app.workers.stages.helpers import (
    JOB_MAX_WALL_MINUTES,
    UPLOAD_DEADLINE_MINUTES,
    WAITING_DEADLINE_MINUTES,
)
from app.workers.tasks import reconcile_stale_stage_runs


def _reconcile_with_session(session: Session) -> dict[str, str | int]:
    with patch("app.workers.stages.reconcile.get_worker_sync_session_factory") as factory:
        factory.return_value = (
            type("Engine", (), {"dispose": lambda self: None})(),
            sessionmaker(session.get_bind(), expire_on_commit=False),
        )
        return reconcile_stale_stage_runs()


def test_reconcile_closes_job_after_wall_deadline_without_cards(
    session: Session, make_job_and_doc: Callable[..., tuple[ProcessingJob, SourceDocument]]
) -> None:
    """Задача старше суток без карточек закрывается в FAILED, чтобы не висеть вечно."""
    job, _ = make_job_and_doc()
    job.created_at = datetime.now(UTC) - timedelta(minutes=JOB_MAX_WALL_MINUTES + 1)
    session.commit()
    job_id = job.id

    result = _reconcile_with_session(session)

    session.expire_all()
    refreshed = session.get(ProcessingJob, job_id)
    assert refreshed is not None
    assert result["deadlines"] == 1
    assert refreshed.workflow_status == "FAILED"
    assert refreshed.processing_outcome == "FAILED"
    assert refreshed.settings_snapshot["last_interruption"]["code"] == "JOB_DEADLINE_EXCEEDED"


def test_reconcile_upload_deadline_closes_scanning_without_files(
    session: Session, make_job_and_doc: Callable[..., tuple[ProcessingJob, SourceDocument]]
) -> None:
    """SCANNING без движения дольше upload-дедлайна не ждёт «призрачные» файлы вечно."""
    job, _ = make_job_and_doc()
    job.workflow_status = "SCANNING"
    job.created_at = datetime.now(UTC) - timedelta(minutes=UPLOAD_DEADLINE_MINUTES + 1)
    session.commit()
    job_id = job.id

    result = _reconcile_with_session(session)

    session.expire_all()
    refreshed = session.get(ProcessingJob, job_id)
    assert refreshed is not None
    assert result["deadlines"] == 1
    assert refreshed.workflow_status == "FAILED"


def test_reconcile_upload_deadline_forwards_matching_when_files_exist(
    session: Session, make_job_and_doc: Callable[..., tuple[ProcessingJob, SourceDocument]]
) -> None:
    """Если файлы успели дойти, SCANNING-дедлайн переводит задачу в MATCHING, а не FAILED."""
    job, document = make_job_and_doc()
    job.workflow_status = "SCANNING"
    job.created_at = datetime.now(UTC) - timedelta(minutes=UPLOAD_DEADLINE_MINUTES + 1)
    job.settings_snapshot = {
        "expected_files": 1,
        "finished_documents": [str(document.id)],
        "round_done_documents": [str(document.id)],
    }
    session.commit()
    job_id = job.id

    result = _reconcile_with_session(session)

    session.expire_all()
    refreshed = session.get(ProcessingJob, job_id)
    assert refreshed is not None
    assert result["deadlines"] == 1
    assert refreshed.workflow_status == "MATCHING"
    assert refreshed.settings_snapshot["uploads_complete"] is True
    assert session.execute(select(OutboxEvent).where(OutboxEvent.event_type == "job.finalize_products")).first()


def test_reconcile_waiting_deadline_closes_stale_ai_decision(
    session: Session, make_job_and_doc: Callable[..., tuple[ProcessingJob, SourceDocument]]
) -> None:
    """AWAITING_AI_DECISION старше срока ожидания пользователя закрывается, а свежий — нет."""
    stale_job, _ = make_job_and_doc()
    stale_job.workflow_status = "AWAITING_AI_DECISION"
    stale_job.created_at = datetime.now(UTC) - timedelta(minutes=WAITING_DEADLINE_MINUTES + 1)

    fresh_job, _ = make_job_and_doc()
    fresh_job.workflow_status = "AWAITING_AI_DECISION"
    fresh_job.created_at = datetime.now(UTC)
    session.commit()
    stale_id, fresh_id = stale_job.id, fresh_job.id

    result = _reconcile_with_session(session)

    session.expire_all()
    stale = session.get(ProcessingJob, stale_id)
    fresh = session.get(ProcessingJob, fresh_id)
    assert stale is not None and fresh is not None
    assert result["deadlines"] == 1
    assert stale.workflow_status == "FAILED"
    assert fresh.workflow_status == "AWAITING_AI_DECISION"


def test_process_document_stage_task_has_time_limits() -> None:
    """Тяжёлый процесс документа не может висеть без лимита."""
    from app.workers.tasks import process_document_stage

    assert process_document_stage.soft_time_limit == 3600
    assert process_document_stage.time_limit == 3900


def test_process_document_stage_soft_limit_marks_document_failed(
    session: Session, make_job_and_doc: Callable[..., tuple[ProcessingJob, SourceDocument]]
) -> None:
    """SoftTimeLimitExceeded помечает файл failed и передаёт его в retry-раунд."""
    from celery.exceptions import SoftTimeLimitExceeded

    from app.workers.stages.document import run_process_document_stage

    job, document = make_job_and_doc()
    job.settings_snapshot = {"expected_files": 1}
    session.commit()
    job_id, document_id = str(job.id), str(document.id)

    with (
        patch(
            "app.workers.stages.document.get_worker_sync_session_factory",
            return_value=(
                type("Engine", (), {"dispose": lambda self: None})(),
                sessionmaker(session.get_bind(), expire_on_commit=False),
            ),
        ),
        patch(
            "app.workers.stages.document.S3StorageService",
            side_effect=SoftTimeLimitExceeded(),
        ),
    ):
        result = run_process_document_stage(job_id, document_id, "quarantine/x", 1)

    assert result["status"] == "timeout"
    session.expire_all()
    refreshed = session.get(ProcessingJob, job.id)
    assert refreshed is not None
    assert document_id in (refreshed.settings_snapshot.get("failed_documents") or [])
