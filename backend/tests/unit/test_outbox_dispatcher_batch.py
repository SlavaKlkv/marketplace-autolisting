"""Тесты process_outbox_batch с mock SQLAlchemy session."""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.config import Settings
from app.models import OutboxEvent
from app.schemas.enums import OutboxStatus
from app.workers.outbox_dispatcher import _celery_call_for_event, process_outbox_batch


def test_ai_resume_outbox_uses_catalog_worker() -> None:
    """После решения пользователя событие запускает задачу продолжения карточек."""
    event = OutboxEvent(
        event_type="job.resume_card_generation",
        payload={"processing_job_id": "job-1", "source_document_id": "doc-1"},
        idempotency_key="resume-1",
        queue_name="catalog_processing",
    )
    assert _celery_call_for_event(event) == (
        "app.workers.tasks.resume_card_generation_stage",
        ["job-1", "doc-1"],
    )


def test_process_outbox_batch_success_and_retry(monkeypatch: pytest.MonkeyPatch) -> None:
    """Успешная публикация → PUBLISHED; ошибка → PENDING с backoff."""
    event_ok = SimpleNamespace(
        id=uuid4(),
        event_type="document.ready_for_processing",
        processing_job_id=None,
        payload={"a": 1},
        idempotency_key="ok",
        status=OutboxStatus.PENDING.value,
        queue_name="catalog_processing",
        attempt_count=0,
        leased_by=None,
        leased_until=None,
        next_attempt_at=None,
        published_at=None,
        last_error=None,
        created_at=datetime.now(UTC),
    )
    event_fail = SimpleNamespace(
        id=uuid4(),
        event_type="document.ready_for_processing",
        processing_job_id=None,
        payload={"a": 2},
        idempotency_key="fail",
        status=OutboxStatus.PENDING.value,
        queue_name="catalog_processing",
        attempt_count=0,
        leased_by=None,
        leased_until=None,
        next_attempt_at=None,
        published_at=None,
        last_error=None,
        created_at=datetime.now(UTC),
    )

    class _Result:
        def scalars(self) -> object:
            return iter([event_ok, event_fail])

    class _Session:
        def execute(self, _stmt: object) -> _Result:
            return _Result()

        def flush(self) -> None:
            return None

        def commit(self) -> None:
            return None

    calls: list[str] = []

    def _publish(
        settings: Settings,
        event: object,
        *,
        body: bytes,
        headers: dict[str, str],
    ) -> None:
        del settings, event, body
        calls.append(headers["idempotency_key"])
        if headers["idempotency_key"] == "fail":
            raise RuntimeError("broker down")

    monkeypatch.setattr("app.workers.outbox_dispatcher._publish_outbox_event", _publish)
    published = process_outbox_batch(_Session(), Settings())  # type: ignore[arg-type]
    assert published == 1
    assert event_ok.status == OutboxStatus.PUBLISHED.value
    assert event_fail.status == OutboxStatus.PENDING.value
    assert event_fail.next_attempt_at is not None
    assert "ok" in calls and "fail" in calls


def test_cancelled_job_is_not_published(monkeypatch: pytest.MonkeyPatch) -> None:
    event = SimpleNamespace(
        id=uuid4(),
        event_type="document.ready_for_processing",
        processing_job_id=uuid4(),
        status=OutboxStatus.PENDING.value,
        published_at=None,
    )

    class _Result:
        def scalars(self) -> object:
            return iter([event])

    class _Session:
        def execute(self, _stmt: object) -> _Result:
            return _Result()

        def get(self, _model: object, _id: object) -> object:
            return SimpleNamespace(workflow_status="CANCELLED")

        def commit(self) -> None:
            return None

    def fail_publish(*_args: object, **_kwargs: object) -> None:
        pytest.fail("cancelled job was published")

    monkeypatch.setattr("app.workers.outbox_dispatcher._publish_outbox_event", fail_publish)
    assert process_outbox_batch(_Session(), Settings()) == 0  # type: ignore[arg-type]
    assert event.status == OutboxStatus.PUBLISHED.value
