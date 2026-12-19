"""Retention загрузок: архивация неактивных задач и каскадное удаление старого архива."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

from sqlalchemy.orm import Session

from app.config import Settings
from app.models import ProcessingJob, ProcessingStageRun, ProductCard, SourceDocument
from app.services.job_retention import archive_inactive_jobs, purge_archived_jobs, run_job_retention


def _settings(**overrides: object) -> Settings:
    return Settings(environment="test", fx_provider_url="", **overrides)  # type: ignore[arg-type]


def _job(session: Session, *, days_ago: int, status: str = "READY_FOR_REVIEW") -> ProcessingJob:
    moment = datetime.now(UTC) - timedelta(days=days_ago)
    job = ProcessingJob(
        workflow_status=status,
        processing_outcome="COMPLETED",
        max_ai_budget=Decimal("5"),
        ai_budget_currency="USD",
        created_at=moment,
        updated_at=moment,
    )
    session.add(job)
    session.commit()
    return job


def test_archive_marks_inactive_jobs_only(session: Session) -> None:
    old = _job(session, days_ago=100)
    fresh = _job(session, days_ago=10)
    already = _job(session, days_ago=200)
    already.archived_at = datetime.now(UTC) - timedelta(days=5)
    session.commit()

    archived = archive_inactive_jobs(session, _settings(job_archive_days=90))

    assert archived == 1
    session.expire_all()
    assert session.get(ProcessingJob, old.id).archived_at is not None  # type: ignore[union-attr]
    assert session.get(ProcessingJob, fresh.id).archived_at is None  # type: ignore[union-attr]
    assert session.get(ProcessingJob, already.id).archived_at is not None  # type: ignore[union-attr]


def test_recent_stage_or_document_activity_keeps_job_active(session: Session) -> None:
    """Активность этапа/документа обновляет их updated_at, а не строку задачи — это тоже активность."""
    old_but_busy = _job(session, days_ago=120, status="GENERATING_CARDS")
    session.add(
        ProcessingStageRun(
            processing_job_id=old_but_busy.id,
            stage_name="card_content",
            status="RUNNING",
            updated_at=datetime.now(UTC) - timedelta(days=1),
        )
    )
    old_with_document = _job(session, days_ago=120, status="PROCESSING")
    session.add(
        SourceDocument(
            processing_job_id=old_with_document.id,
            original_filename="a.pdf",
            content_sha256="1" * 64,
            storage_key="k",
            updated_at=datetime.now(UTC) - timedelta(days=2),
        )
    )
    session.commit()

    assert archive_inactive_jobs(session, _settings(job_archive_days=90)) == 0
    session.expire_all()
    assert session.get(ProcessingJob, old_but_busy.id).archived_at is None  # type: ignore[union-attr]
    assert session.get(ProcessingJob, old_with_document.id).archived_at is None  # type: ignore[union-attr]


def test_archive_disabled_when_days_zero(session: Session) -> None:
    _job(session, days_ago=1000)
    assert archive_inactive_jobs(session, _settings(job_archive_days=0)) == 0


def test_purge_deletes_only_archive_older_than_purge_days_and_cascades(session: Session) -> None:
    """SQLite по умолчанию не применяет FK-каскады — включаем PRAGMA на время проверки."""
    from sqlalchemy import text

    session.execute(text("PRAGMA foreign_keys=ON"))
    expired = _job(session, days_ago=500)
    expired.archived_at = datetime.now(UTC) - timedelta(days=400)
    recent_archive = _job(session, days_ago=300)
    recent_archive.archived_at = datetime.now(UTC) - timedelta(days=30)
    active = _job(session, days_ago=600)
    card = ProductCard(
        card_id=uuid4(),
        fingerprint="fp",
        processing_job_id=expired.id,
        version=1,
        is_latest=True,
        approval_status="APPROVED",
    )
    session.add(card)
    session.commit()
    expired_id, card_id = expired.id, card.id

    purged = purge_archived_jobs(session, _settings(job_purge_days=365))

    assert purged == 1
    session.expire_all()
    assert session.get(ProcessingJob, expired_id) is None
    assert session.get(ProductCard, card_id) is None
    assert session.get(ProcessingJob, recent_archive.id) is not None
    assert session.get(ProcessingJob, active.id) is not None


def test_purge_disabled_when_days_zero(session: Session) -> None:
    job = _job(session, days_ago=1000)
    job.archived_at = datetime.now(UTC) - timedelta(days=900)
    session.commit()
    assert purge_archived_jobs(session, _settings(job_purge_days=0)) == 0
    session.expire_all()
    assert session.get(ProcessingJob, job.id) is not None


def test_run_job_retention_archives_then_purges(session: Session) -> None:
    to_archive = _job(session, days_ago=100)
    to_archive_id = to_archive.id
    to_purge = _job(session, days_ago=500)
    to_purge.archived_at = datetime.now(UTC) - timedelta(days=400)
    to_purge_id = to_purge.id

    result = run_job_retention(session, _settings(job_archive_days=90, job_purge_days=365))

    assert result == {"archived": 1, "purged": 1}
    session.expire_all()
    assert session.get(ProcessingJob, to_purge_id) is None
    archived = session.get(ProcessingJob, to_archive_id)
    assert archived is not None and archived.archived_at is not None


def test_worker_task_runs_retention_with_session_factory() -> None:
    """Celery-задача `apply_job_retention` зарегистрирована и вызывает `run_job_retention`."""
    from unittest.mock import patch

    from app.workers.tasks import run_job_retention_task

    assert run_job_retention_task.name == "app.workers.tasks.apply_job_retention"
    with (
        patch("app.workers.tasks.get_worker_sync_session_factory") as factory,
        patch("app.workers.tasks.run_job_retention") as runner,
    ):
        factory.return_value = (None, _FakeSessionFactory())
        runner.return_value = {"archived": 2, "purged": 1}
        assert run_job_retention_task() == {"archived": 2, "purged": 1}
        runner.assert_called_once()


class _FakeSessionFactory:
    def __call__(self) -> _FakeSessionFactory:
        return self

    def __enter__(self) -> _FakeSessionFactory:
        return self

    def __exit__(self, *_args: object) -> None:
        return None
