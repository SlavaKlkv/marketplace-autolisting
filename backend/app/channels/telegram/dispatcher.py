"""Сборка aiogram Dispatcher."""

from __future__ import annotations

from aiogram import Dispatcher, Router

from app.channels.telegram.handlers import register_all_handlers
from app.channels.telegram.messaging import TelegramMessaging
from app.channels.telegram_keyboards import main_reply_keyboard
from app.config import Settings


def build_dispatcher(settings: Settings) -> Dispatcher:
    """Создаёт Dispatcher с chat-first обработчиками."""
    dispatcher = Dispatcher()
    router = Router()
    reply_kb = main_reply_keyboard()
    messaging = TelegramMessaging(settings)
    register_all_handlers(router, settings=settings, messaging=messaging, reply_kb=reply_kb)
    dispatcher.include_router(router)
    return dispatcher
