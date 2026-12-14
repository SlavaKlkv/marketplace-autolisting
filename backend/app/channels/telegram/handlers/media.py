"""Приём файлов и медиа через Bot API."""

from __future__ import annotations

import asyncio
from uuid import UUID

from aiogram import F, Router
from aiogram.types import Message
from sqlalchemy.orm import Session

from app.channels.chat_ingest import create_or_reuse_job, file_too_large_for_bot, get_owned_job, ingest_file_bytes
from app.channels.telegram._db import run_db
from app.channels.telegram._helpers import require_bot, update_id, user_id
from app.channels.telegram._helpers import typing as send_typing
from app.channels.telegram.constants import logger
from app.channels.telegram.messaging import TelegramMessaging
from app.channels.telegram_format import escape_html
from app.channels.telegram_keyboards import miniapp_upload_keyboard, short_job_id, status_cancel_keyboard
from app.channels.telegram_notifier import bind_telegram_status
from app.channels.telegram_send import send_html
from app.channels.telegram_session import session_store
from app.config import Settings
from app.errors import AppError
from app.models import ProcessingJob


def register_media_handlers(router: Router, *, settings: Settings, messaging: TelegramMessaging) -> None:
    @router.message(F.document | F.photo | F.video)
    async def handle_media(message: Message) -> None:
        chat_id = message.chat.id
        file_name = "upload.bin"
        file_id: str | None = None
        size: int | None = None
        mime: str | None = None
        caption = " ".join((message.caption or "").split()).strip() or None
        if message.document:
            file_id = message.document.file_id
            file_name = message.document.file_name or "document.bin"
            size = message.document.file_size
            mime = message.document.mime_type
        elif message.video:
            file_id = message.video.file_id
            file_name = "video.mp4"
            size = message.video.file_size
            mime = message.video.mime_type
        elif message.photo:
            photo = message.photo[-1]
            file_id = photo.file_id
            file_name = "photo.jpg"
            size = photo.file_size
            mime = "image/jpeg"

        if file_id is None:
            return

        ctx = session_store.get(chat_id)

        if file_too_large_for_bot(settings, size):

            def ensure_job(session: Session) -> UUID:
                if ctx.active_job_id:
                    owned = get_owned_job(session, ctx.active_job_id, user_id(message))
                    if owned is not None:
                        return owned.id
                job = create_or_reuse_job(
                    session,
                    settings,
                    update_id=update_id(message),
                    external_user_id=user_id(message),
                    task_description="Загрузка большого файла через Mini App",
                )
                session.commit()
                session.refresh(job)
                return job.id

            job_id = await asyncio.to_thread(run_db, settings, ensure_job)
            session_store.remember_job(chat_id, job_id)
            limit = settings.telegram_bot_download_limit_mib
            await send_html(
                message,
                f"Файл слишком большой для чата (лимит Bot API ≈ {limit} МиБ). "
                "Загрузите его через Mini App в эту задачу:",
                reply_markup=miniapp_upload_keyboard(settings.telegram_webapp_url, job_id),
            )
            return

        if not session_store.try_acquire(chat_id):
            await send_html(message, "Уже обрабатываю предыдущий запрос — подождите.")
            return
        bot = require_bot(message)
        await send_typing(bot, chat_id)
        status = await send_html(message, "<i>Принимаю файл…</i>")
        try:
            tg_file = await bot.get_file(file_id)
            assert tg_file.file_path
            buf = await bot.download_file(tg_file.file_path)
            assert buf is not None
            data = buf.read()

            def work(session: Session) -> ProcessingJob:
                job: ProcessingJob
                task_hint = caption[:2000] if caption else None
                if ctx.active_job_id:
                    existing = get_owned_job(session, ctx.active_job_id, user_id(message))
                    job = existing or create_or_reuse_job(
                        session,
                        settings,
                        update_id=update_id(message),
                        external_user_id=user_id(message),
                        task_description=task_hint,
                    )
                else:
                    job = create_or_reuse_job(
                        session,
                        settings,
                        update_id=update_id(message),
                        external_user_id=user_id(message),
                        task_description=task_hint,
                    )
                if task_hint and not (job.task_description or "").strip():
                    job.task_description = task_hint
                session.commit()
                session.refresh(job)
                bind_telegram_status(job, chat_id=chat_id, status_message_id=status.message_id)
                session.commit()
                ingest_file_bytes(
                    session,
                    settings,
                    job=job,
                    data=data,
                    filename=file_name,
                    content_type=mime,
                )
                return job

            job = await asyncio.to_thread(run_db, settings, work)
            session_store.remember_job(chat_id, job.id)
            asyncio.create_task(messaging.poll_until_ready(bot, chat_id, job.id))
            from app.channels.telegram_send import safe_edit_html

            await safe_edit_html(
                bot,
                chat_id=chat_id,
                message_id=status.message_id,
                text="<i>Файл принят, обрабатываю…</i>",
                reply_markup=status_cancel_keyboard(short_job_id(job.id)),
            )
        except AppError as exc:
            await send_html(message, f"Не удалось принять файл: {escape_html(exc.message)}")
        except Exception:
            logger.exception("Ошибка media ingest")
            await send_html(message, "Не удалось скачать или обработать файл.")
        finally:
            session_store.release(chat_id)
