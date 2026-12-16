"""Точка входа Telegram-бота: chat-first канал + опциональный Mini App."""

from __future__ import annotations

import asyncio

from app.channels.telegram.bootstrap import configure_bot_commands, configure_bot_menu_button
from app.channels.telegram.dispatcher import build_dispatcher
from app.channels.telegram.runner import run_bot, run_idle_until_stopped
from app.config import get_settings
from app.logging_config import configure_logging

__all__ = [
    "build_dispatcher",
    "configure_bot_commands",
    "configure_bot_menu_button",
    "run_bot",
    "run_idle_until_stopped",
]

if __name__ == "__main__":
    active_settings = get_settings()
    configure_logging(
        level=active_settings.log_level,
        log_format=active_settings.log_format,
        environment=active_settings.environment,
    )
    asyncio.run(run_bot(active_settings))
