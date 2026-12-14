"""Отправка и правка HTML-сообщений Telegram с безопасным fallback."""

from __future__ import annotations

import logging
from typing import Any, cast

from aiogram import Bot
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import InlineKeyboardMarkup, Message, ReplyKeyboardMarkup

from app.channels.telegram_format import ensure_telegram_width, html_to_plain, split_telegram_html

logger = logging.getLogger(__name__)


async def send_html(
    target: Message | Bot,
    text: str,
    *,
    chat_id: int | None = None,
    reply_markup: InlineKeyboardMarkup | ReplyKeyboardMarkup | None = None,
    disable_web_page_preview: bool = True,
) -> Message:
    """Отправляет HTML; при ошибке разметки — plain. Клавиатура только на последней части."""
    # Глобально: короткие статусы («Принимаю файл…») не сжимают пузырь и inline-кнопки.
    widened = ensure_telegram_width(text)
    parts = split_telegram_html(widened) or [""]
    last: Message | None = None
    for index, part in enumerate(parts):
        markup = reply_markup if index == len(parts) - 1 else None
        last = await _send_one(
            target,
            part,
            chat_id=chat_id,
            reply_markup=markup,
            disable_web_page_preview=disable_web_page_preview,
        )
    assert last is not None
    return last


async def safe_edit_html(
    bot: Bot,
    *,
    chat_id: int,
    message_id: int,
    text: str,
    reply_markup: InlineKeyboardMarkup | None = None,
    disable_web_page_preview: bool = True,
) -> Message | None:
    """Редактирует сообщение; игнорирует «message is not modified»; при BadRequest — plain."""
    widened = ensure_telegram_width(text)
    parts = split_telegram_html(widened) or [""]
    body = parts[0]
    try:
        result = await bot.edit_message_text(
            text=body,
            chat_id=chat_id,
            message_id=message_id,
            parse_mode=ParseMode.HTML,
            reply_markup=reply_markup,
            disable_web_page_preview=disable_web_page_preview,
        )
        return result if isinstance(result, Message) else None
    except TelegramBadRequest as exc:
        detail = str(exc).lower()
        if "message is not modified" in detail:
            return None
        try:
            result = await bot.edit_message_text(
                text=html_to_plain(body)[:4096],
                chat_id=chat_id,
                message_id=message_id,
                reply_markup=reply_markup,
                disable_web_page_preview=disable_web_page_preview,
            )
            return result if isinstance(result, Message) else None
        except TelegramBadRequest:
            logger.warning("Не удалось отредактировать сообщение %s/%s", chat_id, message_id)
            return None


async def _send_one(
    target: Message | Bot,
    text: str,
    *,
    chat_id: int | None,
    reply_markup: InlineKeyboardMarkup | ReplyKeyboardMarkup | None,
    disable_web_page_preview: bool,
) -> Message:
    kwargs: dict[str, Any] = {
        "text": text or " ",
        "parse_mode": ParseMode.HTML,
        "reply_markup": reply_markup,
        "disable_web_page_preview": disable_web_page_preview,
    }
    try:
        if isinstance(target, Message):
            return await target.answer(**cast(Any, kwargs))
        if chat_id is None:
            raise ValueError("chat_id обязателен при отправке через Bot")
        return await target.send_message(chat_id=chat_id, **cast(Any, kwargs))
    except TelegramBadRequest:
        plain_kwargs: dict[str, Any] = {
            "text": html_to_plain(text or " ")[:4096],
            "reply_markup": reply_markup,
            "disable_web_page_preview": disable_web_page_preview,
        }
        if isinstance(target, Message):
            return await target.answer(**cast(Any, plain_kwargs))
        assert chat_id is not None
        return await target.send_message(chat_id=chat_id, **cast(Any, plain_kwargs))
