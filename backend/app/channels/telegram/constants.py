"""Константы и общий логгер Telegram-бота."""

from __future__ import annotations

import logging

logger = logging.getLogger(__name__)

HELP_TEXT = (
    "<b>Marketplace AutoListing</b>\n\n"
    "Пришлите описание товара текстом или файл (до лимита Telegram).\n"
    "Большие файлы — через Mini App.\n\n"
    "Команды: /new · /status · /cancel · /help"
)
