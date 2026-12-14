"""Регистрация команд и меню Web App бота."""

from __future__ import annotations

import logging

from aiogram import Bot
from aiogram.types import BotCommand, MenuButtonWebApp, WebAppInfo

from app.config import Settings

logger = logging.getLogger(__name__)


async def configure_bot_commands(bot: Bot) -> None:
    """Регистрирует команды меню бота."""
    await bot.set_my_commands(
        [
            BotCommand(command="start", description="Начать"),
            BotCommand(command="help", description="Справка"),
            BotCommand(command="new", description="Новая задача"),
            BotCommand(command="status", description="Статус текущей задачи"),
            BotCommand(command="cancel", description="Отменить обработку"),
        ]
    )


async def configure_bot_menu_button(bot: Bot, settings: Settings) -> None:
    """Устанавливает кнопку меню Web App, если задан HTTPS Mini App."""
    webapp = settings.telegram_webapp_url.strip()
    if not webapp.startswith("https://"):
        logger.info("Кнопка меню Web App пропущена: TELEGRAM_WEBAPP_URL не использует HTTPS.")
        return
    try:
        await bot.set_chat_menu_button(menu_button=MenuButtonWebApp(text="Приложение", web_app=WebAppInfo(url=webapp)))
    except Exception:
        logger.warning("Не удалось установить setChatMenuButton.", exc_info=True)
