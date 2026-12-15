"""Отображение карточек, ingest и опрос статуса задачи."""

from __future__ import annotations

import asyncio
from typing import Any
from uuid import UUID

from aiogram import Bot
from aiogram.types import CallbackQuery, Message
from sqlalchemy import update
from sqlalchemy.orm import Session

from app.channels.chat_card_ops import apply_job_chat_field_hints, cards_page, preview_card
from app.channels.chat_ingest import create_or_reuse_job, get_owned_job, ingest_text_as_document
from app.channels.telegram._db import run_db
from app.channels.telegram._helpers import callback_message, require_bot, update_id, user_id
from app.channels.telegram._helpers import typing as send_typing
from app.channels.telegram.constants import logger
from app.channels.telegram_format import (
    escape_html,
    format_telegram_job_progress_html,
    telegram_status_heading,
)
from app.channels.telegram_keyboards import (
    card_actions_keyboard,
    cards_list_keyboard,
    pipeline_clarify_keyboard,
    short_job_id,
    status_cancel_keyboard,
)
from app.channels.telegram_media import load_card_primary_image
from app.channels.telegram_notifier import bind_telegram_status
from app.channels.telegram_pipeline_clarify import open_clarifications_for_chat
from app.channels.telegram_send import delete_message_quiet, send_html, send_photo_html
from app.channels.telegram_session import session_store
from app.config import Settings
from app.errors import AppError
from app.models import ProcessingJob
from app.schemas.enums import ApprovalStatus, ProcessingOutcome, WorkflowStatus
from app.services import card_versioning as versioning
from app.services.job_finalize import maybe_enqueue_finalize_if_matching


class TelegramMessaging:
    """Общая логика UI чата для обработчиков."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    async def show_card(
        self,
        message: Message,
        chat_id: int,
        card_id: UUID,
        *,
        notice: str | None = None,
    ) -> None:
        def load_job(session: Session) -> UUID:
            return preview_card(session, card_id, notice=notice).job_id

        job_id = await asyncio.to_thread(run_db, self.settings, load_job)
        job_short = session_store.remember_job(chat_id, job_id)
        await self.send_card_message(
            require_bot(message),
            chat_id,
            job_id=job_id,
            card_id=card_id,
            job_short=job_short,
            notice=notice,
        )

    async def republish_processing_status(
        self,
        bot: Bot,
        chat_id: int,
        job_id: UUID,
        *,
        heading: str,
        progress_html: str,
        old_message_id: int | None,
    ) -> int:
        """Шлёт статус заново в конец чата и обновляет message_id в задаче."""
        if old_message_id is not None:
            await delete_message_quiet(bot, chat_id=chat_id, message_id=int(old_message_id))
        status = await send_html(
            bot,
            f"<i>{escape_html(heading)}</i>\n{progress_html}",
            chat_id=chat_id,
            reply_markup=status_cancel_keyboard(short_job_id(job_id)),
        )

        def bind(session: Session) -> None:
            job = session.get(ProcessingJob, job_id)
            if job is None:
                return
            bind_telegram_status(job, chat_id=chat_id, status_message_id=status.message_id)
            session.commit()

        await asyncio.to_thread(run_db, self.settings, bind)
        return status.message_id

    async def bump_status_to_tail(self, bot: Bot, chat_id: int, job_id: UUID) -> None:
        """Если задача ещё в работе — переносит статус в конец чата после промежуточных сообщений."""
        from app.services.job_progress import build_job_progress

        terminal = {
            WorkflowStatus.READY_FOR_REVIEW.value,
            WorkflowStatus.FAILED.value,
            WorkflowStatus.CANCELLED.value,
        }

        def load(session: Session) -> dict[str, Any] | None:
            job = session.get(ProcessingJob, job_id)
            if job is None or job.workflow_status in terminal:
                return None
            progress = build_job_progress(session, job)
            snap = dict(job.settings_snapshot or {})
            open_count = len(open_clarifications_for_chat(session, job_id))
            workflow = job.workflow_status
            ingest_kind = snap.get("telegram_ingest_kind")
            if open_count and workflow in {
                WorkflowStatus.MATCHING.value,
                WorkflowStatus.AWAITING_CLARIFICATION.value,
                WorkflowStatus.PROCESSING.value,
            }:
                heading = "Нужно уточнение…"
            else:
                heading = telegram_status_heading(workflow, ingest_kind=ingest_kind)
            return {
                "heading": heading,
                "progress_html": format_telegram_job_progress_html(
                    workflow_status=workflow,
                    percent=progress.percent,
                    current_stage=progress.current_stage,
                    cards_total=progress.cards_total,
                    cards_expected=progress.cards_expected,
                    files_done=progress.files_done,
                    files_total=progress.files_total,
                    retry_files_done=progress.retry_files_done,
                    retry_files_total=progress.retry_files_total,
                    ingest_kind=ingest_kind,
                ),
                "message_id": snap.get("telegram_status_message_id"),
            }

        state = await asyncio.to_thread(run_db, self.settings, load)
        if state is None:
            return
        await self.republish_processing_status(
            bot,
            chat_id,
            job_id,
            heading=str(state["heading"]),
            progress_html=str(state["progress_html"]),
            old_message_id=int(state["message_id"]) if state.get("message_id") else None,
        )

    async def show_cards_page(self, target: Message | CallbackQuery, chat_id: int, job_id: UUID, page: int) -> None:
        def load(session: Session) -> Any:
            return cards_page(session, job_id, page)

        data = await asyncio.to_thread(run_db, self.settings, load)
        job_short = session_store.remember_job(chat_id, job_id)
        for _short, _label, card_id in data.items:
            session_store.remember_card(chat_id, card_id)
        if data.total_cards == 0:
            empty = "В задаче пока нет карточек."
            if isinstance(target, Message):
                await send_html(target, empty)
            elif isinstance(target, CallbackQuery):
                cb_msg = callback_message(target)
                if cb_msg is not None:
                    await send_html(cb_msg, empty)
            return
        if data.total_cards == 1:
            msg: Message | None
            if isinstance(target, Message):
                msg = target
            else:
                msg = callback_message(target)
            if msg is not None:
                await self.show_card(msg, chat_id, data.items[0][2])
            return
        markup = cards_list_keyboard(
            job_short=job_short,
            items=[(s, label) for s, label, _ in data.items],
            page=data.page,
            total_pages=data.total_pages,
        )
        if isinstance(target, CallbackQuery):
            from app.channels.telegram_send import safe_edit_html

            cb_msg = callback_message(target)
            if cb_msg is not None and cb_msg.bot is not None:
                await safe_edit_html(
                    cb_msg.bot,
                    chat_id=chat_id,
                    message_id=cb_msg.message_id,
                    text=data.header_html,
                    reply_markup=markup,
                )
        elif isinstance(target, Message):
            await send_html(target, data.header_html, reply_markup=markup)

    async def start_text_ingest(self, message: Message, text: str) -> None:
        chat_id = message.chat.id
        if not session_store.try_acquire(chat_id):
            await send_html(message, "Уже обрабатываю предыдущий запрос — подождите.")
            return
        bot = require_bot(message)
        await send_typing(bot, chat_id)
        status = await send_html(message, "<i>Собираю карточку…</i>")

        def work(session: Session) -> ProcessingJob:
            job = create_or_reuse_job(
                session,
                self.settings,
                update_id=update_id(message),
                external_user_id=user_id(message),
                task_description=text[:2000],
            )
            session.commit()
            session.refresh(job)
            bind_telegram_status(job, chat_id=chat_id, status_message_id=status.message_id)
            session.commit()
            ingest_text_as_document(session, self.settings, job=job, text=text)
            return job

        try:
            job = await asyncio.to_thread(run_db, self.settings, work)
            session_store.remember_job(chat_id, job.id)
            short = short_job_id(job.id)
            from app.channels.telegram_send import safe_edit_html

            await safe_edit_html(
                bot,
                chat_id=chat_id,
                message_id=status.message_id,
                text="<i>Текст принят, собираю карточку…</i>",
                reply_markup=status_cancel_keyboard(short),
            )
            asyncio.create_task(self.poll_until_ready(bot, chat_id, job.id))
        except AppError as exc:
            await send_html(message, f"Не удалось начать: {escape_html(exc.message)}")
        except Exception:
            logger.exception("Ошибка text ingest")
            await send_html(message, "Не удалось обработать текст. Попробуйте ещё раз или Mini App.")
        finally:
            session_store.release(chat_id)

    async def poll_until_ready(self, bot: Bot, chat_id: int, job_id: UUID) -> None:
        from app.channels.telegram_send import safe_edit_html
        from app.services.job_progress import build_job_progress

        terminal = {
            WorkflowStatus.READY_FOR_REVIEW.value,
            WorkflowStatus.PARTIALLY_APPROVED.value,
            WorkflowStatus.APPROVED.value,
            WorkflowStatus.DONE.value,
            WorkflowStatus.FAILED.value,
            WorkflowStatus.CANCELLED.value,
        }
        for _ in range(90):
            await asyncio.sleep(3)

            def snapshot(session: Session) -> dict[str, Any] | None:
                job = session.get(ProcessingJob, job_id)
                if job is None:
                    return None
                # MATCHING без живого finalize (после новых файлов) — переставим.
                if job.workflow_status == WorkflowStatus.MATCHING.value:
                    maybe_enqueue_finalize_if_matching(session, job)
                    session.commit()
                    session.refresh(job)
                progress = build_job_progress(session, job)
                snap = dict(job.settings_snapshot or {})
                open_views = open_clarifications_for_chat(
                    session, job_id, settings=self.settings, with_images=True
                )
                return {
                    "workflow": job.workflow_status,
                    "percent": progress.percent,
                    "stage": progress.current_stage,
                    "cards_total": progress.cards_total,
                    "cards_expected": progress.cards_expected,
                    "files_done": progress.files_done,
                    "files_total": progress.files_total,
                    "retry_files_done": progress.retry_files_done,
                    "retry_files_total": progress.retry_files_total,
                    "ingest_kind": snap.get("telegram_ingest_kind"),
                    "message_id": snap.get("telegram_status_message_id"),
                    "is_ready": job.workflow_status in terminal,
                    "open_clarifications": [
                        {
                            "question_id": view.question_id,
                            "question_version": view.question_version,
                            "question_html": view.question_html,
                            "labels": [opt.label for opt in view.options],
                            "answers": [opt.answer_text for opt in view.options],
                            "image_bytes": view.image_bytes,
                            "image_filename": view.image_filename,
                        }
                        for view in open_views
                    ],
                }

            state = await asyncio.to_thread(run_db, self.settings, snapshot)
            if state is None:
                return
            if state["is_ready"]:
                await self.send_ready_result(bot, chat_id, job_id)
                return

            posted_clarify = False
            for item in state.get("open_clarifications") or []:
                token = session_store.stash_pipeline_clarify(
                    chat_id,
                    job_id=job_id,
                    question_id=str(item["question_id"]),
                    question_version=int(item["question_version"]),
                    answers=list(item["answers"]),
                )
                if token is None:
                    continue
                caption = f"<b>Нужно уточнение</b>\n{item['question_html']}"
                markup = pipeline_clarify_keyboard(token, list(item["labels"]))
                image_bytes = item.get("image_bytes")
                if isinstance(image_bytes, (bytes, bytearray)) and image_bytes:
                    await send_photo_html(
                        bot,
                        photo=bytes(image_bytes),
                        caption_html=caption,
                        filename=str(item.get("image_filename") or "photo.jpg"),
                        chat_id=chat_id,
                        reply_markup=markup,
                    )
                else:
                    await send_html(bot, caption, chat_id=chat_id, reply_markup=markup)
                posted_clarify = True

            workflow = str(state["workflow"])
            ingest_kind = state.get("ingest_kind")
            open_count = len(state.get("open_clarifications") or [])
            if open_count and workflow in {
                WorkflowStatus.MATCHING.value,
                WorkflowStatus.AWAITING_CLARIFICATION.value,
                WorkflowStatus.PROCESSING.value,
            }:
                heading = "Нужно уточнение…"
            else:
                heading = telegram_status_heading(workflow, ingest_kind=ingest_kind)
            progress_html = format_telegram_job_progress_html(
                workflow_status=workflow,
                percent=state["percent"],
                current_stage=state.get("stage"),
                cards_total=int(state.get("cards_total") or 0),
                cards_expected=int(state.get("cards_expected") or 0),
                files_done=int(state.get("files_done") or 0),
                files_total=int(state.get("files_total") or 0),
                retry_files_done=int(state.get("retry_files_done") or 0),
                retry_files_total=int(state.get("retry_files_total") or 0),
                ingest_kind=ingest_kind,
            )
            msg_id = state.get("message_id")
            if posted_clarify:
                # Статус всегда последним сообщением, пока идёт обработка.
                await self.republish_processing_status(
                    bot,
                    chat_id,
                    job_id,
                    heading=heading,
                    progress_html=progress_html,
                    old_message_id=int(msg_id) if msg_id else None,
                )
            elif msg_id:
                await safe_edit_html(
                    bot,
                    chat_id=chat_id,
                    message_id=int(msg_id),
                    text=f"<i>{escape_html(heading)}</i>\n{progress_html}",
                    reply_markup=status_cancel_keyboard(short_job_id(job_id)),
                )
        else:
            # Таймаут опроса — не молчим: подсказка вместо «зависло».
            def final_hint(session: Session) -> str:
                job = session.get(ProcessingJob, job_id)
                if job is None:
                    return "Задача не найдена."
                opens = open_clarifications_for_chat(session, job_id)
                if opens:
                    return (
                        "Обработка ждёт ответа на уточнение выше. "
                        "Нажмите кнопку под вопросом — иначе карточки не соберутся."
                    )
                if job.workflow_status == WorkflowStatus.MATCHING.value:
                    maybe_enqueue_finalize_if_matching(session, job)
                    session.commit()
                    return "Сопоставление ещё идёт — подождите или нажмите /status."
                return (
                    f"Пока без готовых карточек (статус: {escape_html(job.workflow_status)}). "
                    "Проверьте /status или Mini App."
                )

            hint = await asyncio.to_thread(run_db, self.settings, final_hint)
            await send_html(bot, hint, chat_id=chat_id)

    async def send_card_message(
        self,
        bot: Bot,
        chat_id: int,
        *,
        job_id: UUID,
        card_id: UUID,
        job_short: str,
        notice: str | None = None,
    ) -> None:
        """Превью карточки в чат: фото (если есть) + текст и действия."""

        def load(session: Session) -> dict[str, Any]:
            preview = preview_card(session, card_id, notice=notice)
            card = versioning.get_latest_card(session, card_id)
            image = load_card_primary_image(session, self.settings, card)
            return {"preview": preview, "image": image}

        payload = await asyncio.to_thread(run_db, self.settings, load)
        preview = payload["preview"]
        image = payload.get("image")
        card_short = session_store.remember_card(chat_id, card_id)
        markup = card_actions_keyboard(
            card_short=card_short,
            job_short=job_short,
            webapp_base=self.settings.telegram_webapp_url,
            job_id=job_id,
            card_id=card_id,
            can_approve=preview.approval_status == ApprovalStatus.PENDING.value,
            can_export=True,
            can_publish=preview.approval_status == ApprovalStatus.APPROVED.value,
        )
        if image is not None:
            data, filename = image
            await send_photo_html(
                bot,
                photo=data,
                caption_html=preview.html,
                filename=filename,
                chat_id=chat_id,
                reply_markup=markup,
            )
            return
        await send_html(bot, preview.html, chat_id=chat_id, reply_markup=markup)

    async def send_ready_result(self, bot: Bot, chat_id: int, job_id: UUID) -> None:
        def load(session: Session) -> None:
            job = session.get(ProcessingJob, job_id)
            if job is None:
                load._err = "missing"  # type: ignore[attr-defined]
                return
            apply_job_chat_field_hints(session, job)
            session.commit()
            load._job = job  # type: ignore[attr-defined]
            load._page = cards_page(session, job.id, 0)  # type: ignore[attr-defined]

        await asyncio.to_thread(run_db, self.settings, load)
        if getattr(load, "_err", None):
            return
        job = load._job  # type: ignore[attr-defined]
        page = load._page  # type: ignore[attr-defined]
        short = session_store.remember_job(chat_id, job.id)
        # Старое status-сообщение больше не нужно — убираем, чтобы итог был хвостом чата.

        def clear_status_id(session: Session) -> int | None:
            current = session.get(ProcessingJob, job_id)
            if current is None:
                return None
            snap = dict(current.settings_snapshot or {})
            old = snap.pop("telegram_status_message_id", None)
            if old is not None:
                current.settings_snapshot = snap
                session.commit()
            return int(old) if old is not None else None

        old_status = await asyncio.to_thread(run_db, self.settings, clear_status_id)
        if old_status is not None:
            await delete_message_quiet(bot, chat_id=chat_id, message_id=old_status)
        if job.workflow_status == WorkflowStatus.FAILED.value:
            await send_html(
                bot, f"Обработка завершилась с ошибкой.\n<code>{escape_html(str(job.id))}</code>", chat_id=chat_id
            )
            return
        if page.total_cards == 0:
            await send_html(
                bot,
                f"<b>Готово</b>, но карточек нет.\n<code>{escape_html(str(job.id))}</code>",
                chat_id=chat_id,
            )
            return
        await send_html(
            bot,
            f"<b>Готово</b> · карточек: {page.total_cards}",
            chat_id=chat_id,
        )
        for _, _, card_id in page.items:
            await self.send_card_message(bot, chat_id, job_id=job.id, card_id=card_id, job_short=short)

    async def cancel_job(self, message: Message, job_id: UUID) -> None:
        def work(session: Session) -> str:
            job = get_owned_job(session, job_id, user_id(message))
            if job is None:
                return "not_found"
            result = session.execute(
                update(ProcessingJob)
                .where(
                    ProcessingJob.id == job_id,
                    ProcessingJob.workflow_status.in_(
                        (
                            WorkflowStatus.AWAITING_UPLOAD.value,
                            WorkflowStatus.SCANNING.value,
                            WorkflowStatus.PROCESSING.value,
                            WorkflowStatus.MATCHING.value,
                            WorkflowStatus.GENERATING_CARDS.value,
                            WorkflowStatus.AWAITING_CLARIFICATION.value,
                            WorkflowStatus.AWAITING_AI_DECISION.value,
                        )
                    ),
                )
                .values(
                    workflow_status=WorkflowStatus.CANCELLED.value,
                    processing_outcome=ProcessingOutcome.CANCELLED.value,
                )
                .returning(ProcessingJob.id)
            )
            if result.scalar_one_or_none() is None:
                return "not_cancellable"
            session.commit()
            return "ok"

        status = await asyncio.to_thread(run_db, self.settings, work)
        if status == "ok":
            await send_html(message, "Обработка отменена.")
        elif status == "not_found":
            await send_html(message, "Задача не найдена.")
        else:
            await send_html(message, "Обработку уже нельзя отменить.")
