"""TelegramAdapter: InputChannel + проверка initData и идемпотентность update_id."""

from __future__ import annotations

import hashlib
import hmac
import json
from typing import Any
from urllib.parse import parse_qsl

from aiogram import Bot
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import Settings
from app.errors import AppError, ErrorCategory
from app.models import ProcessingJob
from app.schemas.enums import ProcessingOutcome, WorkflowStatus


class TelegramAdapter:
    """Реализация InputChannel для Telegram Bot API / Mini App."""

    def __init__(self, settings: Settings, bot: Bot | None = None) -> None:
        self._settings = settings
        self._bot = bot or (Bot(token=settings.telegram_bot_token) if settings.telegram_bot_token else None)

    async def send_text(self, recipient_id: str, text: str) -> None:
        """Отправляет текстовое сообщение пользователю (HTML при возможности)."""
        if self._bot is None:
            return
        from app.channels.telegram_send import send_html

        await send_html(self._bot, text, chat_id=int(recipient_id))

    async def send_upload_prompt(self, recipient_id: str, job_id: str, webapp_url: str) -> None:
        """Отправляет кнопку открытия Mini App загрузки для конкретного job."""
        if self._bot is None:
            return
        from app.channels.telegram_keyboards import miniapp_upload_keyboard
        from app.channels.telegram_send import send_html

        await send_html(
            self._bot,
            "Добавь материалы через Mini App.",
            chat_id=int(recipient_id),
            reply_markup=miniapp_upload_keyboard(webapp_url, job_id),
        )

    async def download_telegram_file(self, file_id: str) -> bytes:
        """Скачивает файл Bot API по file_id."""
        if self._bot is None:
            raise RuntimeError("Telegram bot не инициализирован")
        tg_file = await self._bot.get_file(file_id)
        assert tg_file.file_path
        buf = await self._bot.download_file(tg_file.file_path)
        if buf is None:
            return b""
        return buf.read()

    def validate_init_data(self, init_data: str) -> dict[str, Any]:
        """Проверяет HMAC-подпись Telegram WebApp initData."""
        if not self._settings.telegram_bot_token:
            raise AppError(
                code="TELEGRAM_NOT_CONFIGURED",
                message="Telegram bot token не настроен.",
                category=ErrorCategory.AUTH_CONFIG,
                http_status=503,
                retryable=False,
            )
        pairs = dict(parse_qsl(init_data, keep_blank_values=True))
        received_hash = pairs.pop("hash", None)
        if not received_hash:
            raise AppError(
                code="INVALID_INIT_DATA",
                message="Отсутствует hash в initData.",
                category=ErrorCategory.AUTH_CONFIG,
                http_status=401,
                retryable=False,
            )
        data_check_string = "\n".join(f"{k}={v}" for k, v in sorted(pairs.items()))
        secret_key = hmac.new(
            b"WebAppData",
            self._settings.telegram_bot_token.encode("utf-8"),
            hashlib.sha256,
        ).digest()
        calculated = hmac.new(secret_key, data_check_string.encode("utf-8"), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(calculated, received_hash):
            raise AppError(
                code="INVALID_INIT_DATA",
                message="Подпись initData недействительна.",
                category=ErrorCategory.AUTH_CONFIG,
                http_status=401,
                retryable=False,
            )
        user_raw = pairs.get("user")
        user = json.loads(user_raw) if user_raw else {}
        return {"user": user, "auth_date": pairs.get("auth_date"), "query_id": pairs.get("query_id")}

    def create_job_from_update(
        self,
        session: Session,
        *,
        update_id: int,
        external_user_id: str,
        task_description: str | None = None,
    ) -> ProcessingJob:
        """Создаёт задачу с защитой от дублей telegram update_id."""
        job = ProcessingJob(
            external_user_id=external_user_id,
            channel="telegram",
            telegram_update_id=update_id,
            task_description=task_description,
            workflow_status=WorkflowStatus.AWAITING_UPLOAD.value,
            processing_outcome=ProcessingOutcome.IN_PROGRESS.value,
            enrichment_settings_snapshot={
                "external_search_enabled": self._settings.external_search_enabled,
                "ai_attribute_generation_enabled": self._settings.ai_attribute_generation_enabled,
            },
            settings_snapshot={},
        )
        session.add(job)
        try:
            session.flush()
        except IntegrityError:
            session.rollback()
            existing = session.query(ProcessingJob).filter(ProcessingJob.telegram_update_id == update_id).one()
            return existing
        return job


def ensure_implements_protocol() -> type[TelegramAdapter]:
    """Явная привязка адаптера для импортов и проверок."""
    return TelegramAdapter
