"""Команды и reply-кнопки главного меню."""

from __future__ import annotations

import asyncio

from aiogram import F, Router
from aiogram.filters import Command, CommandStart
from aiogram.types import Message, ReplyKeyboardMarkup
from sqlalchemy.orm import Session

from app.channels.chat_card_ops import job_status_html
from app.channels.chat_ingest import get_owned_job
from app.channels.telegram._db import run_db
from app.channels.telegram._helpers import user_id
from app.channels.telegram.bootstrap import configure_bot_menu_button
from app.channels.telegram.constants import HELP_TEXT, START_TEXT
from app.channels.telegram.messaging import TelegramMessaging
from app.channels.telegram_keyboards import BTN_NEW_JOB, BTN_STATUS
from app.channels.telegram_send import send_html
from app.channels.telegram_session import session_store
from app.config import Settings


def register_command_handlers(
    router: Router,
    *,
    settings: Settings,
    messaging: TelegramMessaging,
    reply_kb: ReplyKeyboardMarkup,
) -> None:
    @router.message(CommandStart())
    async def handle_start(message: Message) -> None:
        # Default menu button в Bot API иногда не обновляет текст; для чата — стабильно.
        if message.bot is not None:
            await configure_bot_menu_button(message.bot, settings, chat_id=message.chat.id)
        await send_html(message, START_TEXT, reply_markup=reply_kb)

    @router.message(Command("help"))
    async def handle_help(message: Message) -> None:
        await send_html(message, HELP_TEXT, reply_markup=reply_kb)

    @router.message(Command("new"))
    @router.message(F.text == BTN_NEW_JOB)
    async def handle_new(message: Message) -> None:
        ctx = session_store.get(message.chat.id)
        ctx.active_job_id = None
        ctx.active_card_id = None
        ctx.awaiting_field_edit = None
        await send_html(
            message,
            "Новая задача. Пришлите текст товара или файл.",
            reply_markup=reply_kb,
        )

    @router.message(Command("status"))
    @router.message(F.text == BTN_STATUS)
    async def handle_status(message: Message) -> None:
        ctx = session_store.get(message.chat.id)
        if ctx.active_job_id is None:
            await send_html(message, "Активной задачи нет. Пришлите текст или файл.")
            return

        def load(session: Session) -> str | None:
            job = get_owned_job(session, ctx.active_job_id, user_id(message))  # type: ignore[arg-type]
            if job is None:
                return None
            return job_status_html(session, job)

        html = await asyncio.to_thread(run_db, settings, load)
        if html is None:
            await send_html(message, "Задача не найдена или принадлежит другому пользователю.")
            return
        await send_html(message, html)

    @router.message(Command("cancel"))
    async def handle_cancel_cmd(message: Message) -> None:
        ctx = session_store.get(message.chat.id)
        if ctx.active_job_id is None:
            await send_html(message, "Нечего отменять.")
            return
        await messaging.cancel_job(message, ctx.active_job_id)
