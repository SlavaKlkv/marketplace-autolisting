"""Вспомогательные функции для aiogram-обработчиков."""

from __future__ import annotations

from aiogram import Bot
from aiogram.enums import ChatAction
from aiogram.types import CallbackQuery, Message


def require_bot(message: Message) -> Bot:
    if message.bot is None:
        raise RuntimeError("Bot недоступен в контексте сообщения")
    return message.bot


def callback_message(query: CallbackQuery) -> Message | None:
    msg = query.message
    return msg if isinstance(msg, Message) else None


def user_id(message: Message | CallbackQuery) -> str:
    user = message.from_user
    return str(user.id) if user else "0"


def update_id(message: Message) -> int:
    # aiogram Message не всегда несёт update_id; используем message_id как стабильный ключ чата+сообщения.
    return int(f"{message.chat.id % 10_000_000}{message.message_id}"[-9:])


async def typing(bot: Bot, chat_id: int) -> None:
    try:
        await bot.send_chat_action(chat_id, ChatAction.TYPING)
    except Exception:
        pass
