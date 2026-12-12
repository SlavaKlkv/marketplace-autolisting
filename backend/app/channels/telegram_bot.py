"""Точка входа `TelegramAdapter` на базе `aiogram 3`."""

import asyncio
import logging
import signal

from aiogram import Bot, Dispatcher, Router
from aiogram.filters import CommandStart
from aiogram.types import MenuButtonWebApp, Message, WebAppInfo
from aiogram.utils.keyboard import InlineKeyboardBuilder

from app.config import Settings, get_settings
from app.logging_config import configure_logging

logger = logging.getLogger(__name__)


def _upload_keyboard(settings: Settings) -> InlineKeyboardBuilder:
    """Собирает inline-кнопку Web App для загрузки файлов."""
    builder = InlineKeyboardBuilder()
    builder.button(text="Открыть загрузку", web_app=WebAppInfo(url=settings.telegram_webapp_url))
    return builder


def build_dispatcher(settings: Settings) -> Dispatcher:
    """Создаёт `Dispatcher` с базовыми обработчиками команд Telegram-бота."""
    dispatcher = Dispatcher()
    router = Router()

    @router.message(CommandStart())
    async def handle_start(message: Message) -> None:
        await message.answer(
            "Добавь каталоги, прайс-листы и изображения через интерфейс загрузки.",
            reply_markup=_upload_keyboard(settings).as_markup(),
        )

    @router.message()
    async def handle_fallback(message: Message) -> None:
        """Отвечает на любые сообщения кроме /start, снова предлагая Mini App."""
        await message.answer(
            "Загрузка идёт через Mini App. Нажми кнопку ниже или отправь /start.",
            reply_markup=_upload_keyboard(settings).as_markup(),
        )

    dispatcher.include_router(router)
    return dispatcher


async def run_idle_until_stopped(stop_event: asyncio.Event | None = None) -> None:
    """Безопасно ожидает сигнала завершения, если токен бота не задан или режим отключён."""
    event = stop_event or asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, event.set)
        except NotImplementedError:
            pass
    await event.wait()


async def configure_bot_menu_button(bot: Bot, settings: Settings) -> None:
    """Устанавливает кнопку меню Web App в чате бота, если задан HTTPS-адрес Mini App."""
    webapp_url = settings.telegram_webapp_url.strip()
    if not webapp_url.startswith("https://"):
        logger.info("Кнопка меню Web App пропущена: TELEGRAM_WEBAPP_URL не использует HTTPS.")
        return

    try:
        await bot.set_chat_menu_button(
            menu_button=MenuButtonWebApp(
                text="Открыть",
                web_app=WebAppInfo(url=webapp_url),
            )
        )
    except Exception:
        logger.warning("Не удалось установить кнопку меню Web App через setChatMenuButton.", exc_info=True)


async def run_bot(settings: Settings | None = None, stop_event: asyncio.Event | None = None) -> None:
    """Запускает Telegram-бота в polling-режиме или переходит в режим ожидания без падения контейнера."""
    active_settings = settings or get_settings()
    if active_settings.telegram_mode == "disabled" or not active_settings.telegram_bot_token.strip():
        logger.info("TelegramAdapter в режиме ожидания: TELEGRAM_BOT_TOKEN не задан или режим disabled.")
        await run_idle_until_stopped(stop_event=stop_event)
        return

    bot = Bot(token=active_settings.telegram_bot_token)
    dispatcher = build_dispatcher(active_settings)
    try:
        await configure_bot_menu_button(bot, active_settings)
        await dispatcher.start_polling(bot)
    finally:
        await bot.session.close()


if __name__ == "__main__":
    active_settings = get_settings()
    configure_logging(
        level=active_settings.log_level,
        log_format=active_settings.log_format,
        environment=active_settings.environment,
    )
    asyncio.run(run_bot(active_settings))
