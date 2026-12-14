"""Точка входа Telegram-бота: chat-first канал + опциональный Mini App."""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Iterator
from contextlib import contextmanager
import logging
import signal
from typing import Any
from uuid import UUID

from aiogram import Bot, Dispatcher, F, Router
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ChatAction, ParseMode
from aiogram.filters import Command, CommandStart
from aiogram.types import BotCommand, CallbackQuery, MenuButtonWebApp, Message, WebAppInfo
from sqlalchemy.orm import Session

from app.channels.chat_card_ops import (
    apply_freeform_edit,
    approve_or_reject,
    cards_page,
    export_job,
    job_status_html,
    list_export_artifacts,
    preview_card,
    publish_one,
)
from app.channels.chat_ingest import (
    create_or_reuse_job,
    file_too_large_for_bot,
    get_owned_job,
    ingest_file_bytes,
    ingest_text_as_document,
)
from app.channels.chat_intent import TextIntent, classify_text
from app.channels.telegram_format import escape_html
from app.channels.telegram_keyboards import (
    BTN_NEW_JOB,
    BTN_OPEN_MINIAPP,
    BTN_STATUS,
    card_actions_keyboard,
    cards_list_keyboard,
    edit_fields_keyboard,
    main_reply_keyboard,
    miniapp_upload_keyboard,
    product_confirm_keyboard,
    read_more_keyboard,
    short_job_id,
    status_cancel_keyboard,
    webapp_url,
)
from app.channels.telegram_notifier import bind_telegram_status, extract_listing_links
from app.channels.telegram_send import send_html
from app.channels.telegram_session import session_store
from app.config import Settings, get_settings
from app.database import create_sync_engine_and_session
from app.errors import AppError
from app.export.service import ExportService, S3ExportStorage
from app.logging_config import configure_logging
from app.models import ProcessingJob
from app.schemas.enums import ApprovalStatus, WorkflowStatus
from app.services.s3 import S3StorageService


def _require_bot(message: Message) -> Bot:
    if message.bot is None:
        raise RuntimeError("Bot недоступен в контексте сообщения")
    return message.bot


def _callback_message(query: CallbackQuery) -> Message | None:
    msg = query.message
    return msg if isinstance(msg, Message) else None


logger = logging.getLogger(__name__)

HELP_TEXT = (
    "<b>Marketplace AutoListing</b>\n\n"
    "Пришлите описание товара текстом или файл (до лимита Telegram).\n"
    "Большие файлы — через Mini App.\n\n"
    "Команды: /new · /status · /cancel · /help"
)


@contextmanager
def _session_scope(settings: Settings) -> Iterator[Session]:
    engine, factory = create_sync_engine_and_session(settings.sync_database_url)
    try:
        with factory() as session:
            yield session
    finally:
        engine.dispose()


def _run_db(settings: Settings, fn: Callable[[Session], Any]) -> Any:
    with _session_scope(settings) as session:
        return fn(session)


def _user_id(message: Message | CallbackQuery) -> str:
    user = message.from_user
    return str(user.id) if user else "0"


def _update_id(message: Message) -> int:
    # aiogram Message не всегда несёт update_id; используем message_id как стабильный ключ чата+сообщения.
    return int(f"{message.chat.id % 10_000_000}{message.message_id}"[-9:])


async def _typing(bot: Bot, chat_id: int) -> None:
    try:
        await bot.send_chat_action(chat_id, ChatAction.TYPING)
    except Exception:
        pass


async def configure_bot_commands(bot: Bot) -> None:
    """Регистрирует команды меню бота."""
    await bot.set_my_commands(
        [
            BotCommand(command="start", description="Начать"),
            BotCommand(command="help", description="Справка"),
            BotCommand(command="new", description="Новая задача"),
            BotCommand(command="status", description="Статус текущей задачи"),
            BotCommand(command="cancel", description="Отменить обработку"),
        ]
    )


async def configure_bot_menu_button(bot: Bot, settings: Settings) -> None:
    """Устанавливает кнопку меню Web App, если задан HTTPS Mini App."""
    webapp = settings.telegram_webapp_url.strip()
    if not webapp.startswith("https://"):
        logger.info("Кнопка меню Web App пропущена: TELEGRAM_WEBAPP_URL не использует HTTPS.")
        return
    try:
        await bot.set_chat_menu_button(menu_button=MenuButtonWebApp(text="Открыть", web_app=WebAppInfo(url=webapp)))
    except Exception:
        logger.warning("Не удалось установить setChatMenuButton.", exc_info=True)


def build_dispatcher(settings: Settings) -> Dispatcher:
    """Создаёт Dispatcher с chat-first обработчиками."""
    dispatcher = Dispatcher()
    router = Router()
    reply_kb = main_reply_keyboard(
        miniapp_url=settings.telegram_webapp_url if settings.telegram_webapp_url.startswith("https://") else None
    )

    async def _show_card(message: Message, chat_id: int, card_id: UUID) -> None:
        def load(session: Session) -> Any:
            return preview_card(session, card_id)

        preview = await asyncio.to_thread(_run_db, settings, load)
        short = session_store.remember_card(chat_id, card_id)
        job_short = session_store.remember_job(chat_id, preview.job_id)
        markup = card_actions_keyboard(
            card_short=short,
            job_short=job_short,
            webapp_base=settings.telegram_webapp_url,
            job_id=preview.job_id,
            card_id=card_id,
            can_approve=preview.approval_status == ApprovalStatus.PENDING.value,
            can_export=True,
            can_publish=preview.approval_status == ApprovalStatus.APPROVED.value,
        )
        await send_html(message, preview.html, reply_markup=markup)

    async def _show_cards_page(target: Message | CallbackQuery, chat_id: int, job_id: UUID, page: int) -> None:
        def load(session: Session) -> Any:
            return cards_page(session, job_id, page)

        data = await asyncio.to_thread(_run_db, settings, load)
        job_short = session_store.remember_job(chat_id, job_id)
        for _short, _label, card_id in data.items:
            session_store.remember_card(chat_id, card_id)
        if data.total_cards == 0:
            empty = "В задаче пока нет карточек."
            if isinstance(target, Message):
                await send_html(target, empty)
            elif isinstance(target, CallbackQuery):
                cb_msg = _callback_message(target)
                if cb_msg is not None:
                    await send_html(cb_msg, empty)
            return
        if data.total_cards == 1:
            msg: Message | None
            if isinstance(target, Message):
                msg = target
            else:
                msg = _callback_message(target)
            if msg is not None:
                await _show_card(msg, chat_id, data.items[0][2])
            return
        markup = cards_list_keyboard(
            job_short=job_short,
            items=[(s, label) for s, label, _ in data.items],
            page=data.page,
            total_pages=data.total_pages,
        )
        if isinstance(target, CallbackQuery):
            from app.channels.telegram_send import safe_edit_html

            cb_msg = _callback_message(target)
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

    async def _start_text_ingest(message: Message, text: str) -> None:
        chat_id = message.chat.id
        if not session_store.try_acquire(chat_id):
            await send_html(message, "Уже обрабатываю предыдущий запрос — подождите.")
            return
        bot = _require_bot(message)
        await _typing(bot, chat_id)
        status = await send_html(message, "<i>Собираю карточку…</i>")

        def work(session: Session) -> ProcessingJob:
            job = create_or_reuse_job(
                session,
                settings,
                update_id=_update_id(message),
                external_user_id=_user_id(message),
                task_description=text[:2000],
            )
            session.commit()
            session.refresh(job)
            bind_telegram_status(job, chat_id=chat_id, status_message_id=status.message_id)
            session.commit()
            ingest_text_as_document(session, settings, job=job, text=text)
            return job

        try:
            job = await asyncio.to_thread(_run_db, settings, work)
            session_store.remember_job(chat_id, job.id)
            short = short_job_id(job.id)
            from app.channels.telegram_send import safe_edit_html

            await safe_edit_html(
                bot,
                chat_id=chat_id,
                message_id=status.message_id,
                text="<i>Собираю карточку…</i>\nФайлы приняты, идёт обработка.",
                reply_markup=status_cancel_keyboard(short),
            )
            asyncio.create_task(_poll_until_ready(bot, settings, chat_id, job.id))
        except AppError as exc:
            await send_html(message, f"Не удалось начать: {escape_html(exc.message)}")
        except Exception:
            logger.exception("Ошибка text ingest")
            await send_html(message, "Не удалось обработать текст. Попробуйте ещё раз или Mini App.")
        finally:
            session_store.release(chat_id)

    async def _poll_until_ready(bot: Bot, active: Settings, chat_id: int, job_id: UUID) -> None:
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
        for _ in range(60):
            await asyncio.sleep(3)

            def snapshot(session: Session) -> dict[str, Any] | None:
                job = session.get(ProcessingJob, job_id)
                if job is None:
                    return None
                progress = build_job_progress(session, job)
                snap = dict(job.settings_snapshot or {})
                return {
                    "workflow": job.workflow_status,
                    "percent": progress.percent,
                    "stage": progress.current_stage or job.workflow_status,
                    "message_id": snap.get("telegram_status_message_id"),
                    "is_ready": job.workflow_status in terminal,
                }

            state = await asyncio.to_thread(_run_db, active, snapshot)
            if state is None:
                return
            if state["is_ready"]:

                def notify(session: Session) -> None:
                    job = session.get(ProcessingJob, job_id)
                    if job is None:
                        return
                    # Синхронно готовим ответ через общий helper в текущем event loop нельзя —
                    # вызываем блокирующую сборку и шлём снаружи.
                    notify._prepared = job  # type: ignore[attr-defined]
                    notify._page = cards_page(session, job.id, 0)  # type: ignore[attr-defined]

                await asyncio.to_thread(_run_db, active, notify)
                job = getattr(notify, "_prepared", None)
                if job is not None:
                    # Используем реальную сессию ещё раз внутри notify_job_progress
                    def run_notify(session: Session) -> None:
                        fresh = session.get(ProcessingJob, job_id)
                        if fresh is None:
                            return
                        # Сохраняем coroutine result via nest — вместо этого шлём вручную ниже
                        run_notify._fresh = fresh  # type: ignore[attr-defined]

                    await asyncio.to_thread(_run_db, active, run_notify)
                    fresh = getattr(run_notify, "_fresh", None)
                    if fresh is not None:

                        def do(session: Session) -> None:
                            import asyncio as _aio

                            _aio.get_event_loop()  # may fail in thread

                        # Прямой вызов async notify с session в to_thread невозможен — дублируем финал:
                        await _send_ready_result(bot, active, chat_id, job_id)
                return

            msg_id = state.get("message_id")
            if msg_id:
                await safe_edit_html(
                    bot,
                    chat_id=chat_id,
                    message_id=int(msg_id),
                    text=(f"<i>Собираю карточку…</i>\n{state['percent']}% · {escape_html(str(state['stage']))}"),
                    reply_markup=status_cancel_keyboard(short_job_id(job_id)),
                )

    async def _send_ready_result(bot: Bot, active: Settings, chat_id: int, job_id: UUID) -> None:
        def load(session: Session) -> None:
            job = session.get(ProcessingJob, job_id)
            if job is None:
                load._err = "missing"  # type: ignore[attr-defined]
                return
            load._job = job  # type: ignore[attr-defined]
            load._page = cards_page(session, job.id, 0)  # type: ignore[attr-defined]

        await asyncio.to_thread(_run_db, active, load)
        if getattr(load, "_err", None):
            return
        job = load._job  # type: ignore[attr-defined]
        page = load._page  # type: ignore[attr-defined]
        short = session_store.remember_job(chat_id, job.id)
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
        if page.total_cards == 1:
            only = page.items[0]
            session_store.remember_card(chat_id, only[2])

            def prev(session: Session) -> Any:
                return preview_card(session, only[2])

            preview = await asyncio.to_thread(_run_db, active, prev)
            markup = card_actions_keyboard(
                card_short=only[0],
                job_short=short,
                webapp_base=active.telegram_webapp_url,
                job_id=job.id,
                card_id=only[2],
                can_approve=preview.approval_status == ApprovalStatus.PENDING.value,
                can_export=True,
                can_publish=preview.approval_status == ApprovalStatus.APPROVED.value,
            )
            await send_html(bot, preview.html, chat_id=chat_id, reply_markup=markup)
            return
        for _, _, card_id in page.items:
            session_store.remember_card(chat_id, card_id)
        markup = cards_list_keyboard(
            job_short=short,
            items=[(s, label) for s, label, _ in page.items],
            page=page.page,
            total_pages=page.total_pages,
        )
        await send_html(bot, page.header_html, chat_id=chat_id, reply_markup=markup)

    @router.message(CommandStart())
    async def handle_start(message: Message) -> None:
        await send_html(message, HELP_TEXT, reply_markup=reply_kb)

    @router.message(Command("help"))
    async def handle_help(message: Message) -> None:
        await send_html(message, HELP_TEXT, reply_markup=reply_kb)

    @router.message(Command("new"))
    @router.message(F.text == BTN_NEW_JOB)
    async def handle_new(message: Message) -> None:
        ctx = session_store.get(message.chat.id)
        ctx.active_job_id = None
        ctx.active_card_id = None
        ctx.awaiting_field_edit = None
        await send_html(
            message,
            "Новая задача. Пришлите текст товара или файл.",
            reply_markup=reply_kb,
        )

    @router.message(Command("status"))
    @router.message(F.text == BTN_STATUS)
    async def handle_status(message: Message) -> None:
        ctx = session_store.get(message.chat.id)
        if ctx.active_job_id is None:
            await send_html(message, "Активной задачи нет. Пришлите текст или файл.")
            return

        def load(session: Session) -> str | None:
            job = get_owned_job(session, ctx.active_job_id, _user_id(message))  # type: ignore[arg-type]
            if job is None:
                return None
            return job_status_html(session, job)

        html = await asyncio.to_thread(_run_db, settings, load)
        if html is None:
            await send_html(message, "Задача не найдена или принадлежит другому пользователю.")
            return
        await send_html(message, html)

    @router.message(Command("cancel"))
    async def handle_cancel_cmd(message: Message) -> None:
        ctx = session_store.get(message.chat.id)
        if ctx.active_job_id is None:
            await send_html(message, "Нечего отменять.")
            return
        await _cancel_job(message, ctx.active_job_id)

    async def _cancel_job(message: Message, job_id: UUID) -> None:
        from sqlalchemy import update

        from app.schemas.enums import ProcessingOutcome

        def work(session: Session) -> str:
            job = get_owned_job(session, job_id, _user_id(message))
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

        status = await asyncio.to_thread(_run_db, settings, work)
        if status == "ok":
            await send_html(message, "Обработка отменена.")
        elif status == "not_found":
            await send_html(message, "Задача не найдена.")
        else:
            await send_html(message, "Обработку уже нельзя отменить.")

    @router.message(F.text == BTN_OPEN_MINIAPP)
    async def handle_open_miniapp(message: Message) -> None:
        ctx = session_store.get(message.chat.id)
        url = webapp_url(
            settings.telegram_webapp_url,
            job_id=ctx.active_job_id,
            view="upload" if ctx.active_job_id else None,
        )
        if not settings.telegram_webapp_url.startswith("https://"):
            await send_html(
                message,
                "Mini App доступен только по HTTPS. Локально используйте чат или задеплоенный URL.",
            )
            return
        from aiogram.utils.keyboard import InlineKeyboardBuilder

        builder = InlineKeyboardBuilder()
        builder.button(text="Открыть Mini App", web_app=WebAppInfo(url=url))
        await send_html(message, "Откройте интерфейс:", reply_markup=builder.as_markup())

    @router.message(F.document | F.photo | F.video)
    async def handle_media(message: Message) -> None:
        chat_id = message.chat.id
        file_name = "upload.bin"
        file_id: str | None = None
        size: int | None = None
        mime: str | None = None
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
                    owned = get_owned_job(session, ctx.active_job_id, _user_id(message))
                    if owned is not None:
                        return owned.id
                job = create_or_reuse_job(
                    session,
                    settings,
                    update_id=_update_id(message),
                    external_user_id=_user_id(message),
                    task_description="Загрузка большого файла через Mini App",
                )
                session.commit()
                session.refresh(job)
                return job.id

            job_id = await asyncio.to_thread(_run_db, settings, ensure_job)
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
        bot = _require_bot(message)
        await _typing(bot, chat_id)
        status = await send_html(message, "<i>Принимаю файл…</i>")
        try:
            tg_file = await bot.get_file(file_id)
            assert tg_file.file_path
            buf = await bot.download_file(tg_file.file_path)
            assert buf is not None
            data = buf.read()

            def work(session: Session) -> ProcessingJob:
                job: ProcessingJob
                if ctx.active_job_id:
                    existing = get_owned_job(session, ctx.active_job_id, _user_id(message))
                    job = existing or create_or_reuse_job(
                        session,
                        settings,
                        update_id=_update_id(message),
                        external_user_id=_user_id(message),
                    )
                else:
                    job = create_or_reuse_job(
                        session,
                        settings,
                        update_id=_update_id(message),
                        external_user_id=_user_id(message),
                    )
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

            job = await asyncio.to_thread(_run_db, settings, work)
            session_store.remember_job(chat_id, job.id)
            asyncio.create_task(_poll_until_ready(bot, settings, chat_id, job.id))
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

    @router.message(F.text)
    async def handle_text(message: Message) -> None:
        text = (message.text or "").strip()
        if text in {BTN_NEW_JOB, BTN_STATUS, BTN_OPEN_MINIAPP}:
            return
        chat_id = message.chat.id
        ctx = session_store.get(chat_id)

        if ctx.awaiting_field_edit and ctx.active_card_id:
            field = ctx.awaiting_field_edit
            card_id = ctx.active_card_id
            ctx.awaiting_field_edit = None
            target = None if field == "free" else field

            def work(session: Session) -> None:
                apply_freeform_edit(session, card_id, text, target_field=target)

            try:
                await asyncio.to_thread(_run_db, settings, work)
                await send_html(message, "Правка применена.")
                await _show_card(message, chat_id, card_id)
            except Exception:
                logger.exception("edit failed")
                await send_html(message, "Не удалось применить правку.")
            return

        intent = classify_text(text, has_active_card=ctx.active_card_id is not None)
        if intent == TextIntent.HELP:
            await send_html(message, HELP_TEXT, reply_markup=reply_kb)
            return
        if intent == TextIntent.NOISE:
            await send_html(
                message,
                "Пришлите описание товара или файл. Нужна справка — /help.",
                reply_markup=reply_kb,
            )
            return
        if intent == TextIntent.CARD_EDIT_FREEFORM and ctx.active_card_id:
            card_id = ctx.active_card_id

            def work(session: Session) -> None:
                apply_freeform_edit(session, card_id, text)

            try:
                await asyncio.to_thread(_run_db, settings, work)
                await send_html(message, "Учёл правку.")
                await _show_card(message, chat_id, card_id)
            except Exception:
                logger.exception("freeform edit failed")
                await send_html(message, "Не удалось применить запрос.")
            return
        if intent == TextIntent.AMBIGUOUS:
            token = session_store.stash_product_confirm(chat_id, text)
            await send_html(
                message,
                "Это описание товара для карточки?",
                reply_markup=product_confirm_keyboard(token),
            )
            return
        if intent == TextIntent.PRODUCT_LISTING:
            await _start_text_ingest(message, text)
            return
        await send_html(message, "Не понял запрос. Пришлите товар текстом или файл — /help.")

    @router.callback_query(F.data.startswith("intent:"))
    async def handle_intent_cb(query: CallbackQuery) -> None:
        await query.answer()
        parts = (query.data or "").split(":")
        message = _callback_message(query)
        if len(parts) < 3 or message is None:
            return
        action, token = parts[1], parts[2]
        chat_id = message.chat.id
        if action == "no":
            session_store.take_product_confirm(chat_id, token)
            await send_html(message, "Ок, карточку не создаю.")
            return
        text = session_store.take_product_confirm(chat_id, token)
        if not text:
            await send_html(message, "Запрос устарел — пришлите текст снова.")
            return
        await _start_text_ingest(message, text)

    @router.callback_query(F.data.startswith("nav:more:"))
    async def handle_more(query: CallbackQuery) -> None:
        await query.answer()
        token = (query.data or "").split(":")[-1]
        message = _callback_message(query)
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
        message = _callback_message(query)
        if message is None or not query.data:
            return
        parts = query.data.split(":")
        # job:{short}:cards:{page} | job:{short}:cancel | job:{short}:export
        if len(parts) < 3:
            return
        short, action = parts[1], parts[2]
        chat_id = message.chat.id
        job_id = session_store.resolve_job(chat_id, short)
        if job_id is None:
            await send_html(message, "Задача не найдена в сессии — откройте /status.")
            return
        if action == "cancel":
            await _cancel_job(message, job_id)
            return
        if action == "cards":
            page = int(parts[3]) if len(parts) > 3 and parts[3].isdigit() else 0
            await _show_cards_page(query, chat_id, job_id, page)
            return
        if action == "export":

            def work(session: Session) -> list[str]:
                job = get_owned_job(session, job_id, _user_id(query))
                if job is None:
                    return []
                artifacts = export_job(session, settings, job)
                storage = S3ExportStorage(S3StorageService(settings), settings.s3_storage_bucket)
                service = ExportService(storage)
                urls: list[str] = []
                for art in artifacts:
                    try:
                        urls.append(f"{art.format}: {service.download_url(art)}")
                    except Exception:
                        urls.append(f"{art.format}: {art.id}")
                if not urls:
                    for art in list_export_artifacts(session, job_id):
                        urls.append(f"{art.format}: {art.id}")
                return urls

            try:
                urls = await asyncio.to_thread(_run_db, settings, work)
                if not urls:
                    await send_html(message, "Экспорт не удался или нет карточек.")
                else:
                    body = "<b>Экспорт</b>\n" + "\n".join(escape_html(u) for u in urls)
                    await send_html(message, body)
            except Exception:
                logger.exception("export failed")
                await send_html(message, "Не удалось выполнить экспорт.")

    @router.callback_query(F.data.startswith("card:"))
    async def handle_card_cb(query: CallbackQuery) -> None:
        await query.answer()
        message = _callback_message(query)
        if message is None or not query.data:
            return
        parts = query.data.split(":")
        # card:{short}:open|approve|reject|edit|publish|edit:title
        if len(parts) < 3:
            return
        short, action = parts[1], parts[2]
        chat_id = message.chat.id
        card_id = session_store.resolve_card(chat_id, short)
        if card_id is None:
            await send_html(message, "Карточка не найдена в сессии.")
            return
        if action == "open":
            await _show_card(message, chat_id, card_id)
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
                approve_or_reject(session, card_id, decision=decision, reviewer=_user_id(query))

            try:
                await asyncio.to_thread(_run_db, settings, review_work)
                await send_html(
                    message,
                    "Карточка одобрена." if action == "approve" else "Карточка отклонена.",
                )
                await _show_card(message, chat_id, card_id)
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
                result = await asyncio.to_thread(_run_db, settings, publish_work)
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

    dispatcher.include_router(router)
    return dispatcher


async def run_idle_until_stopped(stop_event: asyncio.Event | None = None) -> None:
    """Безопасно ожидает сигнала завершения без токена."""
    event = stop_event or asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, event.set)
        except NotImplementedError:
            pass
    await event.wait()


async def run_bot(settings: Settings | None = None, stop_event: asyncio.Event | None = None) -> None:
    """Запускает polling или idle без падения контейнера."""
    active_settings = settings or get_settings()
    if active_settings.telegram_mode == "disabled" or not active_settings.telegram_bot_token.strip():
        logger.info("TelegramAdapter в режиме ожидания: TELEGRAM_BOT_TOKEN не задан или режим disabled.")
        await run_idle_until_stopped(stop_event=stop_event)
        return

    bot = Bot(
        token=active_settings.telegram_bot_token,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    dispatcher = build_dispatcher(active_settings)
    try:
        await configure_bot_commands(bot)
        await configure_bot_menu_button(bot, active_settings)
        await dispatcher.start_polling(bot)
    finally:
        await bot.session.close()


if __name__ == "__main__":
    active_settings = get_settings()
    configure_logging(
        level=active_settings.log_level,
        log_format=active_settings.log_format,
        environment=active_settings.environment,
    )
    asyncio.run(run_bot(active_settings))
