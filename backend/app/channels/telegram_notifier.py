"""Уведомления пользователя о прогрессе задачи из outbox/worker контекста."""

from __future__ import annotations

import logging
from typing import Any
from uuid import UUID

from aiogram import Bot
from sqlalchemy.orm import Session

from app.channels.telegram_format import (
    escape_html,
    format_telegram_job_progress_html,
    human_stage_label,
    telegram_status_heading,
)
from app.channels.telegram_keyboards import cards_list_keyboard, short_job_id, status_cancel_keyboard
from app.channels.telegram_send import safe_edit_html, send_html
from app.channels.telegram_session import session_store
from app.config import Settings
from app.models import ProcessingJob
from app.schemas.enums import WorkflowStatus
from app.services.job_progress import build_job_progress

logger = logging.getLogger(__name__)

_READY_STATUSES = {
    WorkflowStatus.READY_FOR_REVIEW.value,
    WorkflowStatus.PARTIALLY_APPROVED.value,
    WorkflowStatus.APPROVED.value,
    WorkflowStatus.DONE.value,
}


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


async def notify_job_progress(
    bot: Bot,
    session: Session,
    settings: Settings,
    job: ProcessingJob,
) -> None:
    """Обновляет status-сообщение или шлёт итог, если chat_id известен."""
    snap = dict(job.settings_snapshot or {})
    chat_id = snap.get("telegram_chat_id")
    message_id = snap.get("telegram_status_message_id")
    if not chat_id:
        return
    chat_id_i = int(chat_id)
    progress = build_job_progress(session, job)
    short = short_job_id(job.id)
    session_store.remember_job(chat_id_i, job.id)

    if job.workflow_status in _READY_STATUSES or progress.is_terminal:
        from app.channels.chat_card_ops import apply_job_chat_field_hints, cards_page

        apply_job_chat_field_hints(session, job)
        session.flush()
        page = cards_page(session, job.id, 0)
        text = (
            f"<b>Готово к проверке</b>\n"
            f"Задача <code>{escape_html(str(job.id))}</code>\n"
            f"Карточек: {page.total_cards}\n"
            f"Статус: {escape_html(human_stage_label(job.workflow_status))}"
        )
        if page.total_cards == 0:
            await send_html(bot, text, chat_id=chat_id_i)
            return
        if page.total_cards == 1:
            from app.channels.chat_card_ops import preview_card
            from app.channels.telegram_keyboards import card_actions_keyboard

            only = page.items[0]
            session_store.remember_card(chat_id_i, only[2])
            preview = preview_card(session, only[2])
            markup = card_actions_keyboard(
                card_short=only[0],
                job_short=short,
                webapp_base=settings.telegram_webapp_url,
                job_id=job.id,
                card_id=only[2],
                can_approve=preview.approval_status == "PENDING",
                can_export=True,
                can_publish=preview.approval_status == "APPROVED",
            )
            await send_html(bot, preview.html, chat_id=chat_id_i, reply_markup=markup)
            return

        markup = cards_list_keyboard(
            job_short=short,
            items=[(s, label) for s, label, _ in page.items],
            page=page.page,
            total_pages=page.total_pages,
        )
        for _, _, card_id in page.items:
            session_store.remember_card(chat_id_i, card_id)
        await send_html(bot, page.header_html, chat_id=chat_id_i, reply_markup=markup)
        return

    ingest_kind = snap.get("telegram_ingest_kind")
    body = (
        f"<i>{escape_html(telegram_status_heading(job.workflow_status, ingest_kind=ingest_kind))}</i>\n"
        f"{
            format_telegram_job_progress_html(
                workflow_status=job.workflow_status,
                percent=progress.percent,
                current_stage=progress.current_stage,
                cards_total=progress.cards_total,
                cards_expected=progress.cards_expected,
                files_done=progress.files_done,
                files_total=progress.files_total,
                retry_files_done=progress.retry_files_done,
                retry_files_total=progress.retry_files_total,
                ingest_kind=ingest_kind,
            )
        }"
    )
    markup = status_cancel_keyboard(short)
    if message_id:
        await safe_edit_html(
            bot,
            chat_id=chat_id_i,
            message_id=int(message_id),
            text=body,
            reply_markup=markup,
        )
    else:
        msg = await send_html(bot, body, chat_id=chat_id_i, reply_markup=markup)
        bind_telegram_status(job, chat_id=chat_id_i, status_message_id=msg.message_id)
        session.commit()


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
