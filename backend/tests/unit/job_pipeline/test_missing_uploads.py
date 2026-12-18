"""Недобор файлов относительно expected_files не должен вечно держать PROCESSING."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from unittest.mock import patch

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.models import OutboxEvent, ProcessingJob, SourceDocument
from app.services.job_uploads import confirm_job_uploads
from app.workers.stages.helpers import MISSING_UPLOAD_GRACE_MINUTES, _finish_document
from app.workers.tasks import reconcile_stale_stage_runs


def test_finish_document_waits_while_uploads_incomplete(
    session: Session, make_job_and_doc: Callable[..., tuple[ProcessingJob, SourceDocument]]
) -> None:
    """Пока аплоад не закрыт, 4 из 5 finished не запускают finalize."""
    job, first = make_job_and_doc()
    for idx in range(3):
        session.add(
            SourceDocument(
                processing_job_id=job.id,
                original_filename=f"extra-{idx}.jpg",
                content_sha256=f"{idx}" * 64,
                storage_key=f"quarantine/extra-{idx}.jpg",
                size_bytes=64,
                scan_status="CLEAN",
            )
        )
    docs = list(session.execute(select(SourceDocument).where(SourceDocument.processing_job_id == job.id)).scalars())
    job.settings_snapshot = {
        "expected_files": 5,
        "finished_documents": [str(doc.id) for doc in docs if doc.id != first.id],
        "round_done_documents": [str(doc.id) for doc in docs if doc.id != first.id],
    }
    session.commit()

    _finish_document(session, job_id=job.id, document_id=first.id, failed=False)
    session.refresh(job)
    assert job.workflow_status == "PROCESSING"
    assert session.execute(select(OutboxEvent).where(OutboxEvent.event_type == "job.finalize_products")).first() is None


def test_finish_document_advances_when_uploads_complete_with_shortfall(
    session: Session, make_job_and_doc: Callable[..., tuple[ProcessingJob, SourceDocument]]
) -> None:
    """После uploads_complete ожидаем факт документов, а не declared expected_files."""
    job, first = make_job_and_doc()
    second = SourceDocument(
        processing_job_id=job.id,
        original_filename="second.jpg",
        content_sha256="b" * 64,
        storage_key="quarantine/second.jpg",
        size_bytes=64,
        scan_status="CLEAN",
    )
    session.add(second)
    job.settings_snapshot = {
        "expected_files": 5,
        "uploads_complete": True,
        "finished_documents": [str(second.id)],
        "round_done_documents": [str(second.id)],
    }
    session.commit()

    _finish_document(session, job_id=job.id, document_id=first.id, failed=False)
    session.refresh(job)
    assert job.workflow_status == "MATCHING"
    assert job.settings_snapshot["expected_files"] == 2
    assert job.settings_snapshot["missing_uploads"] == 3
    assert session.execute(select(OutboxEvent).where(OutboxEvent.event_type == "job.finalize_products")).first()


def test_confirm_job_uploads_clamps_expected_and_finalizes(
    session: Session, make_job_and_doc: Callable[..., tuple[ProcessingJob, SourceDocument]]
) -> None:
    job, first = make_job_and_doc()
    job.settings_snapshot = {
        "expected_files": 5,
        "finished_documents": [str(first.id)],
        "round_done_documents": [str(first.id)],
    }
    session.commit()

    confirm_job_uploads(session, job)
    session.commit()
    session.refresh(job)
    assert job.settings_snapshot["uploads_complete"] is True
    assert job.settings_snapshot["expected_files"] == 1
    assert job.settings_snapshot["missing_uploads"] == 4
    assert job.workflow_status == "MATCHING"
    assert session.execute(select(OutboxEvent).where(OutboxEvent.event_type == "job.finalize_products")).first()


def test_reconcile_advances_after_missing_upload_grace(
    session: Session, make_job_and_doc: Callable[..., tuple[ProcessingJob, SourceDocument]]
) -> None:
    """Safety-net: после паузы с последнего файла недобор expected больше не блокирует."""
    job, document = make_job_and_doc()
    stale_at = datetime.now(UTC) - timedelta(minutes=MISSING_UPLOAD_GRACE_MINUTES + 1)
    document.created_at = stale_at
    job.created_at = stale_at
    job.settings_snapshot = {
        "expected_files": 3,
        "finished_documents": [str(document.id)],
        "round_done_documents": [str(document.id)],
    }
    session.commit()
    job_id = job.id

    with patch("app.workers.stages.reconcile.get_worker_sync_session_factory") as factory:
        factory.return_value = (
            type("Engine", (), {"dispose": lambda self: None})(),
            sessionmaker(session.get_bind(), expire_on_commit=False),
        )
        reconcile_stale_stage_runs()

    session.expire_all()
    refreshed = session.get(ProcessingJob, job_id)
    assert refreshed is not None
    assert refreshed.workflow_status == "MATCHING"
    assert refreshed.settings_snapshot["expected_files"] == 1
    assert refreshed.settings_snapshot["uploads_complete"] is True
    assert refreshed.settings_snapshot["missing_uploads"] == 2
    assert session.execute(select(OutboxEvent).where(OutboxEvent.event_type == "job.finalize_products")).first()


def test_finalize_after_cancel_does_not_revive_job(
    session: Session, make_job_and_doc: Callable[..., tuple[ProcessingJob, SourceDocument]]
) -> None:
    """Отмена загрузки: поздний complete-upload не должен воскрешать CANCELLED-задачу."""
    from app.errors import AppError
    from app.services.upload_finalize import ensure_job_accepts_upload

    job, _ = make_job_and_doc()
    job.workflow_status = "CANCELLED"
    job.processing_outcome = "CANCELLED"
    session.commit()

    confirm_job_uploads(session, job)
    session.commit()
    session.refresh(job)
    assert job.workflow_status == "CANCELLED"
    assert job.settings_snapshot is None or "uploads_complete" not in job.settings_snapshot

    from app.config import Settings

    try:
        ensure_job_accepts_upload(session, job, Settings())
    except AppError as exc:
        assert exc.code == "JOB_CANCELLED"
    else:  # pragma: no cover - защитный assert
        raise AssertionError("ensure_job_accepts_upload должен отказать для CANCELLED-задачи")
