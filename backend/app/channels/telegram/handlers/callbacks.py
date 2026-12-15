"""Inline callback-запросы: карточки, задачи, intent, read more."""

from __future__ import annotations

import asyncio
from typing import Any

from aiogram import F, Router
from aiogram.types import BufferedInputFile, CallbackQuery
from sqlalchemy.orm import Session

from app.channels.chat_card_ops import (
    TelegramExportFile,
    apply_hints_to_card,
    apply_job_chat_field_hints,
    approve_or_reject,
    pack_export_files_for_telegram,
    publish_one,
    store_job_chat_field_hints,
)
from app.channels.chat_clarify import ClarificationKind
from app.channels.chat_field_hints import ChatFieldHints, hints_for_field_role
from app.channels.chat_ingest import get_owned_job
from app.channels.telegram._db import run_db
from app.channels.telegram._helpers import callback_message, require_bot, user_id
from app.channels.telegram.constants import logger
from app.channels.telegram.messaging import TelegramMessaging
from app.channels.telegram_format import escape_html
from app.channels.telegram_keyboards import edit_fields_keyboard, read_more_keyboard
from app.channels.telegram_notifier import extract_listing_links
from app.channels.telegram_send import send_html
from app.channels.telegram_session import session_store
from app.config import Settings
from app.errors import AppError
from app.models import ProcessingJob
from app.schemas.enums import ApprovalStatus


def register_callback_handlers(router: Router, *, settings: Settings, messaging: TelegramMessaging) -> None:
    @router.callback_query(F.data.startswith("intent:"))
    async def handle_intent_cb(query: CallbackQuery) -> None:
        await query.answer()
        parts = (query.data or "").split(":")
        message = callback_message(query)
        if len(parts) < 3 or message is None:
            return
        action, token = parts[1], parts[2]
        chat_id = message.chat.id
        pending = session_store.take_clarification(chat_id, token)
        if pending is None:
            await send_html(message, "Запрос устарел — пришлите текст снова.")
            return
        if action == "no":
            await send_html(
                message,
                "Ок, подпись не учитываю." if pending.job_id else "Ок, карточку не создаю.",
            )
            return
        if pending.kind != ClarificationKind.PRODUCT_LISTING:
            await send_html(message, "Запрос устарел — пришлите текст снова.")
            return
        if pending.job_id is not None:
            job_id = pending.job_id
            text = pending.text

            def attach(session: Session) -> None:
                job = get_owned_job(session, job_id, user_id(query))
                if job is None:
                    return
                store_job_chat_field_hints(job, ChatFieldHints(description=text))
                apply_job_chat_field_hints(session, job)
                session.commit()

            await asyncio.to_thread(run_db, settings, attach)
            await send_html(message, "Учёл подпись в карточке.")
            return
        await messaging.start_text_ingest(message, pending.text)

    @router.callback_query(F.data.startswith("clarify:field:"))
    async def handle_field_role_cb(query: CallbackQuery) -> None:
        await query.answer()
        parts = (query.data or "").split(":")
        message = callback_message(query)
        # clarify:field:{price|sku|skip}:{token}
        if len(parts) < 4 or message is None:
            return
        role, token = parts[2], parts[3]
        chat_id = message.chat.id
        pending = session_store.take_clarification(chat_id, token)
        if pending is None or pending.kind != ClarificationKind.FIELD_ROLE:
            await send_html(message, "Запрос устарел — пришлите число снова.")
            return
        if role == "skip":
            await send_html(message, "Ок, число не учитываю.")
            return
        token_value = pending.ambiguous_token or pending.text
        hints = hints_for_field_role(
            role=role,
            token=token_value,
            default_currency=settings.woocommerce_currency or "RUB",
        )
        if hints is None:
            await send_html(message, "Не удалось разобрать значение.")
            return

        job_id = pending.job_id
        card_id = session_store.get(chat_id).active_card_id

        def apply(session: Session) -> str:
            if job_id is not None:
                job = session.get(ProcessingJob, job_id)
                if job is None:
                    return "missing_job"
                store_job_chat_field_hints(job, hints)
                apply_job_chat_field_hints(session, job)
                session.commit()
                return "job"
            if card_id is not None:
                apply_hints_to_card(session, card_id, hints)
                session.commit()
                return "card"
            # Нет задачи/карточки — держим до следующего файла.
            session_store.store_pending_field_hints(chat_id, hints.to_snapshot())
            return "pending"

        try:
            mode = await asyncio.to_thread(run_db, settings, apply)
        except AppError as exc:
            await send_html(message, escape_html(exc.message))
            return
        except Exception:
            logger.exception("field role apply failed")
            await send_html(message, "Не удалось применить значение.")
            return

        if mode == "card" and card_id is not None:
            label = "цену" if role == "price" else "артикул"
            await messaging.show_card(message, chat_id, card_id, notice=f"Записал {label}.")
            return
        if mode == "pending":
            await send_html(message, "Запомнил. Пришлите фото или файл товара — подставлю в карточку.")
            return
        label = "Цену" if role == "price" else "Артикул"
        await send_html(message, f"{label} учту в карточке после обработки.")
        if job_id is not None:
            await messaging.bump_status_to_tail(require_bot(message), chat_id, job_id)

    @router.callback_query(F.data.startswith("pcq:"))
    async def handle_pipeline_clarify_cb(query: CallbackQuery) -> None:
        await query.answer()
        message = callback_message(query)
        parts = (query.data or "").split(":")
        # pcq:{token}:{option_index}
        if message is None or len(parts) < 3:
            return
        token, idx_raw = parts[1], parts[2]
        if not idx_raw.isdigit():
            return
        chat_id = message.chat.id
        pending = session_store.take_pipeline_clarify(chat_id, token)
        if pending is None:
            await send_html(message, "Уточнение устарело — откройте вопрос в Mini App или пришлите файл снова.")
            return
        idx = int(idx_raw)
        if idx < 0 or idx >= len(pending.answers):
            await send_html(message, "Неизвестный вариант ответа.")
            return
        answer = pending.answers[idx]
        job_id = pending.job_id
        question_id = pending.question_id
        question_version = pending.question_version

        def work(session: Session) -> str:
            from app.channels.telegram_pipeline_clarify import answer_pipeline_clarification

            owned = get_owned_job(session, job_id, user_id(query))
            if owned is None:
                return "missing"
            answer_pipeline_clarification(
                session,
                job_id=job_id,
                question_id=question_id,
                answer_text=answer,
                question_version=question_version,
            )
            return "ok"

        try:
            status = await asyncio.to_thread(run_db, settings, work)
        except AppError as exc:
            await send_html(message, escape_html(exc.message))
            return
        except Exception:
            logger.exception("pipeline clarify answer failed")
            await send_html(message, "Не удалось сохранить ответ. Попробуйте в Mini App.")
            return
        if status != "ok":
            await send_html(message, "Задача не найдена.")
            return
        bot = require_bot(message)
        await send_html(message, "Ответ принят, продолжаю обработку…")
        await messaging.bump_status_to_tail(bot, chat_id, job_id)
        asyncio.create_task(messaging.poll_until_ready(bot, chat_id, job_id))

    @router.callback_query(F.data.startswith("nav:more:"))
    async def handle_more(query: CallbackQuery) -> None:
        await query.answer()
        token = (query.data or "").split(":")[-1]
        message = callback_message(query)
        if message is None:
            return
        part = session_store.pop_more_part(message.chat.id, token)
        if not part:
            await send_html(message, "Больше текста нет.")
            return
        remaining = session_store.get(message.chat.id).more_parts.get(token)
        markup = read_more_keyboard(token) if remaining else None
        await send_html(message, part, reply_markup=markup)

    @router.callback_query(F.data.startswith("job:"))
    async def handle_job_cb(query: CallbackQuery) -> None:
        await query.answer()
        message = callback_message(query)
        if message is None or not query.data:
            return
        parts = query.data.split(":")
        if len(parts) < 3:
            return
        short, action = parts[1], parts[2]
        chat_id = message.chat.id
        job_id = session_store.resolve_job(chat_id, short)
        if job_id is None:
            await send_html(message, "Задача не найдена в сессии — откройте /status.")
            return
        if action == "cancel":
            await messaging.cancel_job(message, job_id)
            return
        if action == "cards":
            page = int(parts[3]) if len(parts) > 3 and parts[3].isdigit() else 0
            await messaging.show_cards_page(query, chat_id, job_id, page)
            return
        if action == "export":

            def work(session: Session) -> list[TelegramExportFile]:
                job = get_owned_job(session, job_id, user_id(query))
                if job is None:
                    return []
                return pack_export_files_for_telegram(session, settings, job)

            try:
                files = await asyncio.to_thread(run_db, settings, work)
                if not files:
                    await send_html(message, "Экспорт не удался или нет карточек.")
                else:
                    formats = ", ".join(f.format for f in files)
                    await send_html(
                        message,
                        f"<b>Экспорт готов</b>\nФайлы: {escape_html(formats)}",
                    )
                    bot = require_bot(message)
                    for item in files:
                        await bot.send_document(
                            chat_id=message.chat.id,
                            document=BufferedInputFile(item.data, filename=item.filename),
                            caption=item.format,
                        )
            except Exception:
                logger.exception("export failed")
                await send_html(message, "Не удалось выполнить экспорт.")

    @router.callback_query(F.data.startswith("card:"))
    async def handle_card_cb(query: CallbackQuery) -> None:
        await query.answer()
        message = callback_message(query)
        if message is None or not query.data:
            return
        parts = query.data.split(":")
        if len(parts) < 3:
            return
        short, action = parts[1], parts[2]
        chat_id = message.chat.id
        card_id = session_store.resolve_card(chat_id, short)
        if card_id is None:
            await send_html(message, "Карточка не найдена в сессии.")
            return
        if action == "open":
            await messaging.show_card(message, chat_id, card_id)
            return
        if action == "edit":
            if len(parts) >= 4:
                field = parts[3]
                ctx = session_store.get(chat_id)
                ctx.active_card_id = card_id
                ctx.awaiting_field_edit = field
                labels = {
                    "title": "название",
                    "price": "цену",
                    "description": "описание",
                    "free": "свободный текст правки",
                }
                await send_html(message, f"Пришлите следующим сообщением {labels.get(field, field)}.")
                return
            await send_html(message, "Что правим?", reply_markup=edit_fields_keyboard(short))
            return
        if action in {"approve", "reject"}:
            decision = ApprovalStatus.APPROVED if action == "approve" else ApprovalStatus.REJECTED

            def review_work(session: Session) -> None:
                approve_or_reject(session, card_id, decision=decision, reviewer=user_id(query))

            try:
                await asyncio.to_thread(run_db, settings, review_work)
                notice = "Карточка одобрена." if action == "approve" else "Карточка отклонена."
                await messaging.show_card(message, chat_id, card_id, notice=notice)
            except AppError as exc:
                await send_html(message, escape_html(exc.message))
            except Exception:
                logger.exception("review failed")
                await send_html(message, "Не удалось изменить статус.")
            return
        if action == "publish":

            def publish_work(session: Session) -> Any:
                return publish_one(session, settings, card_id)

            try:
                result = await asyncio.to_thread(run_db, settings, publish_work)
                listing, admin = extract_listing_links(result)
                lines = ["<b>Публикация</b>"]
                if listing:
                    lines.append(f'<a href="{escape_html(listing)}">Открыть в магазине</a>')
                if admin:
                    lines.append(f'<a href="{escape_html(admin)}">Админка</a>')
                if len(lines) == 1:
                    status = getattr(result, "status", None) or getattr(result, "error_message", "готово")
                    lines.append(escape_html(str(status)))
                await send_html(message, "\n".join(lines))
            except Exception:
                logger.exception("publish failed")
                await send_html(message, "Не удалось опубликовать.")
