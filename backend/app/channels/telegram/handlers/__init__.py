"""Регистрация всех роутов chat-first бота."""

from __future__ import annotations

from aiogram import Router
from aiogram.types import ReplyKeyboardMarkup

from app.channels.telegram.handlers.callbacks import register_callback_handlers
from app.channels.telegram.handlers.commands import register_command_handlers
from app.channels.telegram.handlers.media import register_media_handlers
from app.channels.telegram.handlers.text import register_text_handlers
from app.channels.telegram.messaging import TelegramMessaging
from app.config import Settings


def register_all_handlers(
    router: Router,
    *,
    settings: Settings,
    messaging: TelegramMessaging,
    reply_kb: ReplyKeyboardMarkup,
) -> None:
    register_command_handlers(router, settings=settings, messaging=messaging, reply_kb=reply_kb)
    register_media_handlers(router, settings=settings, messaging=messaging)
    register_text_handlers(router, settings=settings, messaging=messaging, reply_kb=reply_kb)
    register_callback_handlers(router, settings=settings, messaging=messaging)
