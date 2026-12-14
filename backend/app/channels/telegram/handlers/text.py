"""Текстовые сообщения: intent, правки, ingest."""

from __future__ import annotations

import asyncio

from aiogram import F, Router
from aiogram.types import Message, ReplyKeyboardMarkup
from sqlalchemy.orm import Session

from app.channels.chat_card_ops import apply_freeform_edit
from app.channels.chat_intent import TextIntent, classify_text
from app.channels.telegram._db import run_db
from app.channels.telegram.constants import HELP_TEXT, logger
from app.channels.telegram.messaging import TelegramMessaging
from app.channels.telegram_format import escape_html
from app.channels.telegram_keyboards import BTN_NEW_JOB, BTN_STATUS, product_confirm_keyboard
from app.channels.telegram_send import send_html
from app.channels.telegram_session import session_store
from app.config import Settings
from app.errors import AppError


def register_text_handlers(
    router: Router,
    *,
    settings: Settings,
    messaging: TelegramMessaging,
    reply_kb: ReplyKeyboardMarkup,
) -> None:
    @router.message(F.text)
    async def handle_text(message: Message) -> None:
        text = (message.text or "").strip()
        if text in {BTN_NEW_JOB, BTN_STATUS}:
            return
        chat_id = message.chat.id
        ctx = session_store.get(chat_id)

        if ctx.awaiting_field_edit and ctx.active_card_id:
            field = ctx.awaiting_field_edit
            card_id = ctx.active_card_id
            ctx.awaiting_field_edit = None
            target = None if field == "free" else field

            def work(session: Session) -> None:
                apply_freeform_edit(session, card_id, text, target_field=target)

            try:
                await asyncio.to_thread(run_db, settings, work)
                await messaging.show_card(message, chat_id, card_id, notice="Правка применена.")
            except AppError as exc:
                await send_html(message, escape_html(exc.message))
            except Exception:
                logger.exception("edit failed")
                await send_html(message, "Не удалось применить правку.")
            return

        intent = classify_text(text, has_active_card=ctx.active_card_id is not None)
        if intent == TextIntent.HELP:
            await send_html(message, HELP_TEXT, reply_markup=reply_kb)
            return
        if intent == TextIntent.NOISE:
            await send_html(
                message,
                "Пришлите описание товара или файл. Нужна справка — /help.",
                reply_markup=reply_kb,
            )
            return
        if intent == TextIntent.CARD_EDIT_FREEFORM and ctx.active_card_id:
            card_id = ctx.active_card_id

            def work(session: Session) -> None:
                apply_freeform_edit(session, card_id, text)

            try:
                await asyncio.to_thread(run_db, settings, work)
                await messaging.show_card(message, chat_id, card_id, notice="Учёл правку.")
            except AppError as exc:
                await send_html(message, escape_html(exc.message))
            except Exception:
                logger.exception("freeform edit failed")
                await send_html(message, "Не удалось применить запрос.")
            return
        if intent == TextIntent.AMBIGUOUS:
            token = session_store.stash_product_confirm(chat_id, text)
            await send_html(
                message,
                "Это описание товара для карточки?",
                reply_markup=product_confirm_keyboard(token),
            )
            return
        if intent == TextIntent.PRODUCT_LISTING:
            await messaging.start_text_ingest(message, text)
            return
        await send_html(message, "Не понял запрос. Пришлите товар текстом или файл — /help.")
