"""Отправка и правка HTML-сообщений Telegram с безопасным fallback."""

from __future__ import annotations

import logging
from typing import Any, cast

from aiogram import Bot
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import (
    BufferedInputFile,
    InlineKeyboardMarkup,
    Message,
    ReplyKeyboardMarkup,
)

from app.channels.telegram_format import ensure_telegram_width, html_to_plain, split_telegram_html

logger = logging.getLogger(__name__)

_TELEGRAM_CAPTION_LIMIT = 1024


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


async def send_photo_html(
    target: Message | Bot,
    *,
    photo: bytes,
    caption_html: str,
    filename: str = "photo.jpg",
    chat_id: int | None = None,
    reply_markup: InlineKeyboardMarkup | ReplyKeyboardMarkup | None = None,
) -> Message:
    """Фото с HTML-подписью; при ошибке разметки — plain. Длинный текст — вторым сообщением."""
    caption = (caption_html or "").strip()
    file = BufferedInputFile(photo, filename=filename or "photo.jpg")
    use_caption = caption if len(caption) <= _TELEGRAM_CAPTION_LIMIT else ""
    overflow = caption if not use_caption and caption else ""
    kwargs: dict[str, Any] = {
        "photo": file,
        "caption": use_caption or None,
        "parse_mode": ParseMode.HTML if use_caption else None,
        "reply_markup": reply_markup if not overflow else None,
    }
    try:
        if isinstance(target, Message):
            sent = await target.answer_photo(**cast(Any, kwargs))
        else:
            if chat_id is None:
                raise ValueError("chat_id обязателен при отправке через Bot")
            sent = await target.send_photo(chat_id=chat_id, **cast(Any, kwargs))
    except TelegramBadRequest:
        plain_caption = html_to_plain(use_caption)[:_TELEGRAM_CAPTION_LIMIT] if use_caption else None
        plain_kwargs: dict[str, Any] = {
            "photo": BufferedInputFile(photo, filename=filename or "photo.jpg"),
            "caption": plain_caption,
            "reply_markup": reply_markup if not overflow else None,
        }
        if isinstance(target, Message):
            sent = await target.answer_photo(**cast(Any, plain_kwargs))
        else:
            assert chat_id is not None
            sent = await target.send_photo(chat_id=chat_id, **cast(Any, plain_kwargs))
    if overflow:
        await send_html(target, overflow, chat_id=chat_id, reply_markup=reply_markup)
    return sent


async def delete_message_quiet(bot: Bot, *, chat_id: int, message_id: int) -> None:
    """Удаляет сообщение; ошибки Telegram игнорирует."""
    try:
        await bot.delete_message(chat_id=chat_id, message_id=message_id)
    except TelegramBadRequest:
        return
    except Exception:  # noqa: BLE001
        logger.debug("Не удалось удалить сообщение %s/%s", chat_id, message_id, exc_info=True)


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
