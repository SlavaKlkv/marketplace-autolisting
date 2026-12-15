"""Регистрация команд и меню Web App бота."""

from __future__ import annotations

import logging

from aiogram import Bot
from aiogram.types import BotCommand, MenuButtonWebApp, WebAppInfo

from app.config import Settings

logger = logging.getLogger(__name__)

_MENU_BUTTON_TEXT = "Open"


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


async def configure_bot_menu_button(
    bot: Bot,
    settings: Settings,
    *,
    chat_id: int | None = None,
) -> None:
    """Устанавливает кнопку меню Web App (default и/или для конкретного чата).

    Telegram иногда «залипает» на default-кнопке после смены текста: `setChatMenuButton`
    без `chat_id` отвечает ok, но `getChatMenuButton` остаётся со старым текстом.
    Для чата пользователя кнопка стабильно обновляется — поэтому при /start
    дополнительно ставим её с `chat_id`.
    """
    webapp = settings.telegram_webapp_url.strip()
    if not webapp.startswith("https://"):
        logger.info("Кнопка меню Web App пропущена: TELEGRAM_WEBAPP_URL не использует HTTPS.")
        return
    menu = MenuButtonWebApp(text=_MENU_BUTTON_TEXT, web_app=WebAppInfo(url=webapp))
    try:
        await bot.set_chat_menu_button(menu_button=menu)
        if chat_id is not None:
            await bot.set_chat_menu_button(chat_id=chat_id, menu_button=menu)
    except Exception:
        logger.warning("Не удалось установить setChatMenuButton.", exc_info=True)
