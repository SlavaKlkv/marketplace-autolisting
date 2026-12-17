"""Координаты status-сообщения задачи в чате и хелперы ответа по публикации."""

from __future__ import annotations

import logging
from typing import Any
from uuid import UUID

from sqlalchemy.orm import Session

from app.config import Settings
from app.models import ProcessingJob

logger = logging.getLogger(__name__)


def bind_telegram_status(
    job: ProcessingJob,
    *,
    chat_id: int,
    status_message_id: int,
) -> None:
    """Сохраняет координаты status-сообщения в settings_snapshot задачи."""
    snap = dict(job.settings_snapshot or {})
    snap["telegram_chat_id"] = chat_id
    snap["telegram_status_message_id"] = status_message_id
    job.settings_snapshot = snap


def maybe_notify_from_worker(settings: Settings, session: Session, job_id: UUID) -> None:
    """Синхронный хук для worker: планирует async notify при наличии токена.

    В polling-боте основной путь — периодический poll статуса из handlers.
    Worker-хук оставлен как точка расширения (лог + snapshot).
    """
    job = session.get(ProcessingJob, job_id)
    if job is None:
        return
    snap = dict(job.settings_snapshot or {})
    if not snap.get("telegram_chat_id"):
        return
    logger.info(
        "Job %s workflow=%s — Telegram chat %s ожидает обновления",
        job_id,
        job.workflow_status,
        snap.get("telegram_chat_id"),
    )


def extract_listing_links(result: Any) -> tuple[str | None, str | None]:
    """Достаёт listing_url / admin_url из результата публикации."""
    listing = getattr(result, "listing_url", None)
    admin = getattr(result, "admin_url", None)
    if listing is None and isinstance(result, dict):
        listing = result.get("listing_url")
        admin = result.get("admin_url")
    return listing, admin
