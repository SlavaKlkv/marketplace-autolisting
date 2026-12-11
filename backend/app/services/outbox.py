"""Запись событий Transactional Outbox в одной транзакции с бизнес-изменениями."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy.orm import Session

from app.models import OutboxEvent
from app.schemas.enums import OutboxStatus
from app.workers.celery_app import QUEUE_CATALOG_PROCESSING


def enqueue_outbox_event(
    session: Session,
    *,
    event_type: str,
    idempotency_key: str,
    payload: dict[str, Any],
    processing_job_id: UUID | None = None,
    queue_name: str = QUEUE_CATALOG_PROCESSING,
) -> OutboxEvent:
    """Создаёт PENDING outbox-событие с уникальным idempotency_key."""
    existing = session.query(OutboxEvent).filter(OutboxEvent.idempotency_key == idempotency_key).one_or_none()
    if existing is not None:
        return existing

    event = OutboxEvent(
        processing_job_id=processing_job_id,
        event_type=event_type,
        payload=payload,
        idempotency_key=idempotency_key,
        status=OutboxStatus.PENDING.value,
        queue_name=queue_name,
    )
    session.add(event)
    session.flush()
    return event
