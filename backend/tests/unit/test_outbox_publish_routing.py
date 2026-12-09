"""Маршрутизация outbox → Celery и нормализация RabbitMQ vhost для pika."""

from __future__ import annotations

from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.workers.outbox_dispatcher import _celery_call_for_event, _pika_url_parameters


def test_pika_normalizes_empty_vhost_from_double_slash() -> None:
    """`amqp://host:5672//` у pika даёт пустой vhost — нормализуем в `/`."""
    params = _pika_url_parameters("amqp://guest:guest@rabbitmq:5672//")
    assert params.virtual_host == "/"


def test_pika_keeps_encoded_default_vhost() -> None:
    """Явный `%2F` остаётся корнем vhost."""
    params = _pika_url_parameters("amqp://guest:guest@rabbitmq:5672/%2F")
    assert params.virtual_host == "/"


def test_celery_call_for_document_ready() -> None:
    """document.ready_for_processing → process_document_stage с id и ключом S3."""
    event = SimpleNamespace(
        event_type="document.ready_for_processing",
        payload={
            "processing_job_id": "job-1",
            "source_document_id": "doc-1",
            "storage_key": "quarantine/a.pdf",
        },
        processing_job_id=uuid4(),
    )
    call = _celery_call_for_event(event)  # type: ignore[arg-type]
    assert call == (
        "app.workers.tasks.process_document_stage",
        ["job-1", "doc-1", "quarantine/a.pdf"],
    )


def test_celery_call_unknown_event_returns_none() -> None:
    """Неизвестные типы остаются сырым envelope (не Celery-задача)."""
    event = SimpleNamespace(
        event_type="card.user_request",
        payload={"card_id": "c1"},
        processing_job_id=None,
    )
    assert _celery_call_for_event(event) is None  # type: ignore[arg-type]


def test_pika_import_required(monkeypatch: pytest.MonkeyPatch) -> None:
    """Без pika нормализация параметров должна падать явно."""
    import builtins

    real_import = builtins.__import__

    def _fake_import(name: str, *args: object, **kwargs: object) -> object:
        if name == "pika":
            raise ImportError("no pika")
        return real_import(name, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(builtins, "__import__", _fake_import)
    with pytest.raises(RuntimeError, match="pika"):
        _pika_url_parameters("amqp://guest:guest@rabbitmq:5672//")
