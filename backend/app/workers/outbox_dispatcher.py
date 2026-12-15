"""Диспетчер Transactional Outbox с арендой и publisher confirms."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
import json
import logging
import random
import signal
import socket
import threading
from typing import Any
from urllib.parse import urlparse
import uuid

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.logging_config import configure_logging
from app.models import OutboxEvent, ProcessingJob
from app.schemas.enums import OutboxStatus, WorkflowStatus
from app.workers.celery_app import celery_app
from app.workers.worker_db import dispose_worker_sync_engine, get_worker_sync_session_factory

logger = logging.getLogger(__name__)

MAX_ATTEMPTS = 8
LEASE_SECONDS = 30


def _pika_url_parameters(rabbitmq_url: str) -> Any:
    """Строит параметры pika; пустой vhost из `...:5672//` нормализует в `/`."""
    try:
        import pika
    except ImportError as exc:  # pragma: no cover
        raise RuntimeError("Пакет pika обязателен для OutboxDispatcher") from exc

    params = pika.URLParameters(rabbitmq_url)
    # pika трактует `amqp://host:5672//` как virtual_host='', Celery/kombu — как `/`
    if not params.virtual_host:
        params.virtual_host = "/"
    return params


def _celery_call_for_event(event: OutboxEvent) -> tuple[str, list[Any]] | None:
    """Сопоставляет тип outbox-события с Celery-задачей и позиционными аргументами."""
    payload = event.payload if isinstance(event.payload, dict) else {}
    if event.event_type == "document.ready_for_processing":
        return (
            "app.workers.tasks.process_document_stage",
            [
                str(payload["processing_job_id"]),
                str(payload["source_document_id"]),
                str(payload["storage_key"]),
            ],
        )
    if event.event_type == "document.retry_processing":
        return (
            "app.workers.tasks.process_document_stage",
            [
                str(payload["processing_job_id"]),
                str(payload["source_document_id"]),
                str(payload["storage_key"]),
                int(payload["round_number"]),
            ],
        )
    if event.event_type == "job.resume_card_generation":
        return (
            "app.workers.tasks.resume_card_generation_stage",
            [str(payload["processing_job_id"]), str(payload["source_document_id"])],
        )
    if event.event_type == "job.finalize_products":
        return ("app.workers.tasks.finalize_job_products", [str(payload["processing_job_id"])])
    return None


def _publish_amqp(settings: Settings, *, queue_name: str, body: bytes, headers: dict[str, str]) -> None:
    """Публикует сырое сообщение в RabbitMQ с confirm.select (DLQ и fallback)."""
    import pika

    params = _pika_url_parameters(settings.rabbitmq_url)
    connection = pika.BlockingConnection(params)
    try:
        channel = connection.channel()
        channel.confirm_delivery()
        channel.queue_declare(queue=queue_name, durable=True)
        channel.queue_declare(queue=f"{queue_name}.dlq", durable=True)
        channel.basic_publish(
            exchange="",
            routing_key=queue_name,
            body=body,
            properties=pika.BasicProperties(
                delivery_mode=2,
                content_type="application/json",
                headers=headers,
            ),
            mandatory=True,
        )
    finally:
        connection.close()


def _publish_outbox_event(
    settings: Settings,
    event: OutboxEvent,
    *,
    body: bytes,
    headers: dict[str, str],
) -> None:
    """Публикует событие как Celery-задачу; без маппинга — только audit (без сырого AMQP).

    Сырой envelope в Celery-очередь давал `Received and deleted unknown message`
    (например `clarification.answered`): воркер глотал сообщение и ничего не делал.
    """
    celery_call = _celery_call_for_event(event)
    if celery_call is None:
        logger.info(
            "outbox_event_without_celery_mapping",
            extra={"event_type": event.event_type, "event_id": str(event.id)},
        )
        return
    task_name, args = celery_call
    celery_app.send_task(
        task_name,
        args=args,
        queue=event.queue_name,
        headers=headers,
    )


def _backoff_seconds(attempt: int) -> float:
    base = min(300.0, 2.0**attempt)
    return base + random.uniform(0, 1.0)


def process_outbox_batch(session: Session, settings: Settings, *, limit: int = 20) -> int:
    """Выбирает pending/expired lease события, публикует и обновляет статусы."""
    now = datetime.now(UTC)
    worker_id = f"{socket.gethostname()}:{uuid.uuid4().hex[:8]}"
    stmt = (
        select(OutboxEvent)
        .where(
            or_(
                OutboxEvent.status == OutboxStatus.PENDING.value,
                (OutboxEvent.status == OutboxStatus.LEASED.value)
                & (OutboxEvent.leased_until.is_not(None))
                & (OutboxEvent.leased_until < now),
            )
        )
        .where(or_(OutboxEvent.next_attempt_at.is_(None), OutboxEvent.next_attempt_at <= now))
        .order_by(OutboxEvent.created_at.asc())
        .limit(limit)
        .with_for_update(skip_locked=True)
    )
    events = list(session.execute(stmt).scalars())
    published = 0
    for event in events:
        if event.event_type == "document.ready_for_processing" and event.processing_job_id is not None:
            job = session.get(ProcessingJob, event.processing_job_id)
            if job is not None and job.workflow_status == WorkflowStatus.CANCELLED.value:
                event.status = OutboxStatus.PUBLISHED.value
                event.published_at = now
                continue
        event.status = OutboxStatus.LEASED.value
        event.leased_by = worker_id
        event.leased_until = now + timedelta(seconds=LEASE_SECONDS)
        event.attempt_count += 1
        session.flush()
        body = json.dumps(
            {
                "event_id": str(event.id),
                "event_type": event.event_type,
                "payload": event.payload,
                "idempotency_key": event.idempotency_key,
            },
            ensure_ascii=False,
        ).encode("utf-8")
        headers = {"idempotency_key": event.idempotency_key, "event_type": event.event_type}
        try:
            _publish_outbox_event(settings, event, body=body, headers=headers)
            event.status = OutboxStatus.PUBLISHED.value
            event.published_at = datetime.now(UTC)
            event.last_error = None
            published += 1
        except Exception as exc:  # noqa: BLE001
            event.last_error = str(exc)[:1000]
            if event.attempt_count >= MAX_ATTEMPTS:
                event.status = OutboxStatus.DEAD.value
                try:
                    _publish_amqp(
                        settings,
                        queue_name=f"{event.queue_name}.dlq",
                        body=body,
                        headers={"idempotency_key": event.idempotency_key, "dead": "1"},
                    )
                except Exception:  # noqa: BLE001
                    logger.exception("Не удалось опубликовать в DLQ %s", event.id)
            else:
                event.status = OutboxStatus.PENDING.value
                event.next_attempt_at = datetime.now(UTC) + timedelta(seconds=_backoff_seconds(event.attempt_count))
            event.leased_until = None
            event.leased_by = None
    session.commit()
    return published


def run_dispatcher_loop(poll_interval_seconds: float = 2.0, stop_event: threading.Event | None = None) -> None:
    """Цикл опроса outbox_events с корректной обработкой сигнала завершения."""
    event = stop_event or threading.Event()
    settings = get_settings()

    def _handle_stop(_signum: int, _frame: object) -> None:
        event.set()

    if threading.current_thread() is threading.main_thread():
        signal.signal(signal.SIGINT, _handle_stop)
        signal.signal(signal.SIGTERM, _handle_stop)

    _, session_factory = get_worker_sync_session_factory()
    logger.info("OutboxDispatcher запущен (интервал опроса %.1f с).", poll_interval_seconds)
    try:
        while not event.is_set():
            with session_factory() as session:
                try:
                    process_outbox_batch(session, settings)
                except Exception:
                    logger.exception("Ошибка цикла OutboxDispatcher")
                    session.rollback()
            event.wait(timeout=poll_interval_seconds)
    finally:
        dispose_worker_sync_engine()
    logger.info("OutboxDispatcher остановлен.")


def rabbitmq_is_reachable(rabbitmq_url: str, timeout: float = 1.5) -> bool:
    """Лёгкая TCP-проверка RabbitMQ без утечки credentials в сообщениях."""
    parsed = urlparse(rabbitmq_url)
    host = parsed.hostname or "localhost"
    port = parsed.port or 5672
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


if __name__ == "__main__":
    active_settings = get_settings()
    configure_logging(
        level=active_settings.log_level,
        log_format=active_settings.log_format,
        environment=active_settings.environment,
    )
    run_dispatcher_loop()
