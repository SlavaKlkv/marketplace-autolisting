"""Константы и общий логгер Telegram-бота."""

from __future__ import annotations

import logging

logger = logging.getLogger(__name__)

HELP_TEXT = (
    "<b>Marketplace AutoListing</b>\n\n"
    "Пришлите описание товара сообщением и/или файлом до 20 МБ.\n"
    "Файлы большего размера — через Mini App.\n\n"
    "Команды: /new · /status · /cancel · /help"
)
