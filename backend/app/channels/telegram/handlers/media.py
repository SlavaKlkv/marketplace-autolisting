"""Приём файлов и медиа через Bot API."""

from __future__ import annotations

import asyncio
from uuid import UUID

from aiogram import F, Router
from aiogram.types import Message
from sqlalchemy.orm import Session

from app.channels.chat_card_ops import store_job_chat_field_hints
from app.channels.chat_clarify import ClarificationKind
from app.channels.chat_field_hints import CaptionDisposition, plan_caption_text
from app.channels.chat_ingest import (
    create_or_reuse_job,
    file_too_large_for_bot,
    get_owned_job,
    ingest_file_bytes,
    job_exceeds_task_size,
)
from app.channels.telegram._db import run_db
from app.channels.telegram._helpers import require_bot, update_id, user_id
from app.channels.telegram._helpers import typing as send_typing
from app.channels.telegram.constants import logger
from app.channels.telegram.messaging import TelegramMessaging
from app.channels.telegram_format import escape_html
from app.channels.telegram_keyboards import (
    field_role_keyboard,
    miniapp_upload_keyboard,
    product_confirm_keyboard,
    short_job_id,
    status_cancel_keyboard,
)
from app.channels.telegram_notifier import bind_telegram_status
from app.channels.telegram_send import send_html
from app.channels.telegram_session import session_store
from app.config import Settings
from app.errors import AppError, UploadErrorCode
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

        async def send_miniapp_upload_prompt(text: str, task_description: str) -> None:
            """Просит загрузить файл через Mini App с кнопкой в текущую/новую задачу."""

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
                    task_description=task_description,
                )
                session.commit()
                session.refresh(job)
                return job.id

            job_id = await asyncio.to_thread(run_db, settings, ensure_job)
            session_store.remember_job(chat_id, job_id)
            await send_html(
                message,
                text,
                reply_markup=miniapp_upload_keyboard(settings.telegram_webapp_url, job_id),
            )

        existing_job_id: UUID | None = None
        active_job_id = ctx.active_job_id
        if active_job_id is not None:

            def find_owned(session: Session) -> UUID | None:
                owned = get_owned_job(session, active_job_id, user_id(message))
                return owned.id if owned is not None else None

            existing_job_id = await asyncio.to_thread(run_db, settings, find_owned)

        if existing_job_id is not None and size is not None and size > 0:
            exceeds = await asyncio.to_thread(
                run_db,
                settings,
                lambda db: job_exceeds_task_size(db, settings, job_id=existing_job_id, additional_bytes=size),
            )
            if exceeds:
                await send_miniapp_upload_prompt(
                    f"Файл превысит суммарный лимит размера задачи ({settings.max_task_size_gib} ГБ). "
                    "Откройте Mini App, чтобы загрузить его частично или начать новую задачу:",
                    "Загрузка большого файла через Mini App",
                )
                return

        if file_too_large_for_bot(settings, size):
            limit = settings.telegram_bot_download_limit_mib
            await send_miniapp_upload_prompt(
                f"Файл слишком большой для чата (лимит Bot API ≈ {limit} МиБ). "
                "Загрузите его через Mini App в эту задачу:",
                "Загрузка большого файла через Mini App",
            )
            return

        if not session_store.try_acquire(chat_id):
            await send_html(message, "Уже обрабатываю предыдущий запрос — подождите.")
            return
        bot = require_bot(message)
        await send_typing(bot, chat_id)
        status = await send_html(message, "<i>Принимаю файл…</i>")
        default_currency = settings.woocommerce_currency or "RUB"
        plan = plan_caption_text(caption, default_currency=default_currency)
        pending_session_hints = session_store.take_pending_field_hints(chat_id)
        try:
            tg_file = await bot.get_file(file_id)
            assert tg_file.file_path
            buf = await bot.download_file(tg_file.file_path)
            assert buf is not None
            data = buf.read()

            def work(session: Session) -> tuple[ProcessingJob, tuple[ClarificationKind, str, str | None] | None]:
                job: ProcessingJob
                if ctx.active_job_id:
                    existing = get_owned_job(session, ctx.active_job_id, user_id(message))
                    job = existing or create_or_reuse_job(
                        session,
                        settings,
                        update_id=update_id(message),
                        external_user_id=user_id(message),
                    )
                else:
                    job = create_or_reuse_job(
                        session,
                        settings,
                        update_id=update_id(message),
                        external_user_id=user_id(message),
                    )
                if pending_session_hints:
                    store_job_chat_field_hints(job, pending_session_hints)
                clarify: tuple[ClarificationKind, str, str | None] | None = None
                if plan.disposition == CaptionDisposition.APPLY_HINTS:
                    store_job_chat_field_hints(job, plan.hints)
                elif plan.disposition == CaptionDisposition.PRODUCT_LISTING:
                    store_job_chat_field_hints(job, plan.hints)
                elif plan.disposition == CaptionDisposition.CLARIFY_FIELD_ROLE:
                    clarify = (
                        ClarificationKind.FIELD_ROLE,
                        plan.raw_text,
                        plan.ambiguous_token,
                    )
                elif plan.disposition == CaptionDisposition.CLARIFY_PRODUCT_LISTING:
                    clarify = (ClarificationKind.PRODUCT_LISTING, plan.raw_text, None)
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
                return job, clarify

            job, clarify_after = await asyncio.to_thread(run_db, settings, work)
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
            if clarify_after is not None:
                kind, text, ambiguous = clarify_after
                token = session_store.stash_clarification(
                    chat_id,
                    kind=kind,
                    text=text,
                    job_id=job.id,
                    ambiguous_token=ambiguous,
                )
                if kind == ClarificationKind.FIELD_ROLE:
                    await send_html(
                        message,
                        f"В подписи к файлу: <code>{escape_html(ambiguous or text)}</code>\n"
                        "Это цена, артикул или не учитывать?",
                        reply_markup=field_role_keyboard(token),
                    )
                else:
                    await send_html(
                        message,
                        "Подпись к файлу похожа на описание товара. Учесть её в карточке?",
                        reply_markup=product_confirm_keyboard(token),
                    )
        except AppError as exc:
            if exc.code == UploadErrorCode.TASK_SIZE_EXCEEDED.value:
                await send_miniapp_upload_prompt(
                    "Файл превысит суммарный лимит размера задачи "
                    f"({settings.max_task_size_gib} ГБ). Откройте Mini App:",
                    "Загрузка большого файла через Mini App",
                )
            else:
                await send_html(message, f"Не удалось принять файл: {escape_html(exc.message)}")
        except Exception:
            logger.exception("Ошибка media ingest")
            await send_html(message, "Не удалось скачать или обработать файл.")
        finally:
            session_store.release(chat_id)
