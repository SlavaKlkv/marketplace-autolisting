"""Inline callback-запросы: карточки, задачи, intent, read more."""

from __future__ import annotations

import asyncio
from typing import Any

from aiogram import F, Router
from aiogram.types import CallbackQuery
from sqlalchemy.orm import Session

from app.channels.chat_card_ops import (
    approve_or_reject,
    export_job,
    list_export_artifacts,
    publish_one,
)
from app.channels.chat_ingest import get_owned_job
from app.channels.telegram._db import run_db
from app.channels.telegram._helpers import callback_message, user_id
from app.channels.telegram.constants import logger
from app.channels.telegram.messaging import TelegramMessaging
from app.channels.telegram_format import escape_html
from app.channels.telegram_keyboards import edit_fields_keyboard, read_more_keyboard
from app.channels.telegram_notifier import extract_listing_links
from app.channels.telegram_send import send_html
from app.channels.telegram_session import session_store
from app.config import Settings
from app.errors import AppError
from app.export.service import ExportService, S3ExportStorage
from app.schemas.enums import ApprovalStatus
from app.services.s3 import S3StorageService


def register_callback_handlers(router: Router, *, settings: Settings, messaging: TelegramMessaging) -> None:
    @router.callback_query(F.data.startswith("intent:"))
    async def handle_intent_cb(query: CallbackQuery) -> None:
        await query.answer()
        parts = (query.data or "").split(":")
        message = callback_message(query)
        if len(parts) < 3 or message is None:
            return
        action, token = parts[1], parts[2]
        chat_id = message.chat.id
        if action == "no":
            session_store.take_product_confirm(chat_id, token)
            await send_html(message, "Ок, карточку не создаю.")
            return
        text = session_store.take_product_confirm(chat_id, token)
        if not text:
            await send_html(message, "Запрос устарел — пришлите текст снова.")
            return
        await messaging.start_text_ingest(message, text)

    @router.callback_query(F.data.startswith("nav:more:"))
    async def handle_more(query: CallbackQuery) -> None:
        await query.answer()
        token = (query.data or "").split(":")[-1]
        message = callback_message(query)
        if message is None:
            return
        part = session_store.pop_more_part(message.chat.id, token)
        if not part:
            await send_html(message, "Больше текста нет.")
            return
        remaining = session_store.get(message.chat.id).more_parts.get(token)
        markup = read_more_keyboard(token) if remaining else None
        await send_html(message, part, reply_markup=markup)

    @router.callback_query(F.data.startswith("job:"))
    async def handle_job_cb(query: CallbackQuery) -> None:
        await query.answer()
        message = callback_message(query)
        if message is None or not query.data:
            return
        parts = query.data.split(":")
        if len(parts) < 3:
            return
        short, action = parts[1], parts[2]
        chat_id = message.chat.id
        job_id = session_store.resolve_job(chat_id, short)
        if job_id is None:
            await send_html(message, "Задача не найдена в сессии — откройте /status.")
            return
        if action == "cancel":
            await messaging.cancel_job(message, job_id)
            return
        if action == "cards":
            page = int(parts[3]) if len(parts) > 3 and parts[3].isdigit() else 0
            await messaging.show_cards_page(query, chat_id, job_id, page)
            return
        if action == "export":

            def work(session: Session) -> list[str]:
                job = get_owned_job(session, job_id, user_id(query))
                if job is None:
                    return []
                artifacts = export_job(session, settings, job)
                storage = S3ExportStorage(S3StorageService(settings), settings.s3_storage_bucket)
                service = ExportService(storage)
                urls: list[str] = []
                for art in artifacts:
                    try:
                        urls.append(f"{art.format}: {service.download_url(art)}")
                    except Exception:
                        urls.append(f"{art.format}: {art.id}")
                if not urls:
                    for art in list_export_artifacts(session, job_id):
                        urls.append(f"{art.format}: {art.id}")
                return urls

            try:
                urls = await asyncio.to_thread(run_db, settings, work)
                if not urls:
                    await send_html(message, "Экспорт не удался или нет карточек.")
                else:
                    body = "<b>Экспорт</b>\n" + "\n".join(escape_html(u) for u in urls)
                    await send_html(message, body)
            except Exception:
                logger.exception("export failed")
                await send_html(message, "Не удалось выполнить экспорт.")

    @router.callback_query(F.data.startswith("card:"))
    async def handle_card_cb(query: CallbackQuery) -> None:
        await query.answer()
        message = callback_message(query)
        if message is None or not query.data:
            return
        parts = query.data.split(":")
        if len(parts) < 3:
            return
        short, action = parts[1], parts[2]
        chat_id = message.chat.id
        card_id = session_store.resolve_card(chat_id, short)
        if card_id is None:
            await send_html(message, "Карточка не найдена в сессии.")
            return
        if action == "open":
            await messaging.show_card(message, chat_id, card_id)
            return
        if action == "edit":
            if len(parts) >= 4:
                field = parts[3]
                ctx = session_store.get(chat_id)
                ctx.active_card_id = card_id
                ctx.awaiting_field_edit = field
                labels = {
                    "title": "название",
                    "price": "цену",
                    "description": "описание",
                    "free": "свободный текст правки",
                }
                await send_html(message, f"Пришлите следующим сообщением {labels.get(field, field)}.")
                return
            await send_html(message, "Что правим?", reply_markup=edit_fields_keyboard(short))
            return
        if action in {"approve", "reject"}:
            decision = ApprovalStatus.APPROVED if action == "approve" else ApprovalStatus.REJECTED

            def review_work(session: Session) -> None:
                approve_or_reject(session, card_id, decision=decision, reviewer=user_id(query))

            try:
                await asyncio.to_thread(run_db, settings, review_work)
                await send_html(
                    message,
                    "Карточка одобрена." if action == "approve" else "Карточка отклонена.",
                )
                await messaging.show_card(message, chat_id, card_id)
            except AppError as exc:
                await send_html(message, escape_html(exc.message))
            except Exception:
                logger.exception("review failed")
                await send_html(message, "Не удалось изменить статус.")
            return
        if action == "publish":

            def publish_work(session: Session) -> Any:
                return publish_one(session, settings, card_id)

            try:
                result = await asyncio.to_thread(run_db, settings, publish_work)
                listing, admin = extract_listing_links(result)
                lines = ["<b>Публикация</b>"]
                if listing:
                    lines.append(f'<a href="{escape_html(listing)}">Открыть в магазине</a>')
                if admin:
                    lines.append(f'<a href="{escape_html(admin)}">Админка</a>')
                if len(lines) == 1:
                    status = getattr(result, "status", None) or getattr(result, "error_message", "готово")
                    lines.append(escape_html(str(status)))
                await send_html(message, "\n".join(lines))
            except Exception:
                logger.exception("publish failed")
                await send_html(message, "Не удалось опубликовать.")
