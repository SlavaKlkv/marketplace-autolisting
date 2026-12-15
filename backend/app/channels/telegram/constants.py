"""Константы и общий логгер Telegram-бота."""

from __future__ import annotations

import logging

logger = logging.getLogger(__name__)

START_TEXT = (
    "Пришлите описание товара сообщением и/или файлом до 20 МБ.\n"
    "Файлы большего размера — через Mini App.\n\n"
    "Команды: /new · /status · /cancel · /help"
)

HELP_TEXT = (
    "<b>Marketplace AutoListing</b>\n\n"
    "Автоматизация обработки сообщений и файлов, создания карточек для маркетплейсов "
    "с Вашим редактированием и подтверждением и их экспорта/размещения.\n\n"
    "/start — начать\n"
    "/new — новая задача\n"
    "/status — статус текущей обработки\n"
    "/cancel — отменить текущую задачу\n"
    "/help — эта справка"
)
