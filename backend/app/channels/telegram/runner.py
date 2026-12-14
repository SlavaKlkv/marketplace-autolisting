"""Запуск polling и graceful shutdown."""

from __future__ import annotations

import asyncio
import logging
import signal

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode

from app.channels.telegram.bootstrap import configure_bot_commands, configure_bot_menu_button
from app.channels.telegram.dispatcher import build_dispatcher
from app.config import Settings, get_settings

logger = logging.getLogger(__name__)


async def run_idle_until_stopped(stop_event: asyncio.Event | None = None) -> None:
    """Безопасно ожидает сигнала завершения без токена."""
    event = stop_event or asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, event.set)
        except NotImplementedError:
            pass
    await event.wait()


async def run_bot(settings: Settings | None = None, stop_event: asyncio.Event | None = None) -> None:
    """Запускает polling или idle без падения контейнера."""
    active_settings = settings or get_settings()
    if active_settings.telegram_mode == "disabled" or not active_settings.telegram_bot_token.strip():
        logger.info("TelegramAdapter в режиме ожидания: TELEGRAM_BOT_TOKEN не задан или режим disabled.")
        await run_idle_until_stopped(stop_event=stop_event)
        return

    bot = Bot(
        token=active_settings.telegram_bot_token,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    dispatcher: Dispatcher = build_dispatcher(active_settings)
    try:
        await configure_bot_commands(bot)
        await configure_bot_menu_button(bot, active_settings)
        await dispatcher.start_polling(bot)
    finally:
        await bot.session.close()
