"""Доставка pipeline-уточнений (media / product_merge) в Telegram-чат."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from uuid import UUID

from sqlalchemy.orm import Session

from app.channels.telegram_format import escape_html
from app.channels.telegram_media import load_clarification_image
from app.config import Settings
from app.models import ProcessingJob, UserClarification
from app.schemas.enums import ClarificationStatus
from app.services.clarification import (
    answer_clarification,
    list_clarifications,
    resolve_clarification,
)
from app.services.job_finalize import maybe_enqueue_finalize_if_matching
from app.services.outbox import enqueue_outbox_event


@dataclass(frozen=True, slots=True)
class ClarificationOptionView:
    """Вариант ответа для inline-кнопки."""

    label: str
    answer_text: str


@dataclass(frozen=True, slots=True)
class OpenClarificationView:
    """Открытое уточнение для показа в чате."""

    question_id: str
    question_version: int
    question_html: str
    options: list[ClarificationOptionView]
    image_bytes: bytes | None = None
    image_filename: str = "photo.jpg"


def _option_label(option: dict[str, Any]) -> str:
    label = str(option.get("label") or "").strip()
    if label:
        return label
    action = str(option.get("action") or "").strip()
    if action == "merge":
        return "Объединить"
    if action == "keep_separate":
        return "Оставить разными"
    if action == "skip":
        return "Не товар / пропустить"
    product_id = option.get("product_id")
    if product_id:
        return str(product_id)[:12]
    return "Вариант"


def _option_answer(option: dict[str, Any]) -> str | None:
    """Текст ответа, который ждёт resolve_clarification."""
    action = option.get("action")
    if isinstance(action, str) and action.strip():
        return action.strip()
    product_id = option.get("product_id")
    if product_id:
        return str(product_id)
    return None


def clarification_options(item: UserClarification) -> list[ClarificationOptionView]:
    """Нормализует answer_options в кнопки с короткими подписями."""
    views: list[ClarificationOptionView] = []
    for raw in item.answer_options or []:
        if not isinstance(raw, dict):
            continue
        answer = _option_answer(raw)
        if not answer:
            continue
        views.append(ClarificationOptionView(label=_option_label(raw), answer_text=answer))
    return views


def open_clarifications_for_chat(
    session: Session,
    job_id: UUID,
    *,
    settings: Settings | None = None,
    with_images: bool = False,
) -> list[OpenClarificationView]:
    """Открытые уточнения задачи, которые нужно показать пользователю в чате."""
    items = list_clarifications(session, job_id, ClarificationStatus.OPEN)
    views: list[OpenClarificationView] = []
    for item in items:
        options = clarification_options(item)
        if not options:
            continue
        image_bytes: bytes | None = None
        image_filename = "photo.jpg"
        if with_images and settings is not None:
            loaded = load_clarification_image(session, settings, item)
            if loaded is not None:
                image_bytes, image_filename = loaded
        views.append(
            OpenClarificationView(
                question_id=item.question_id,
                question_version=item.question_version,
                question_html=escape_html(item.question_text),
                options=options,
                image_bytes=image_bytes,
                image_filename=image_filename,
            )
        )
    return views


def answer_pipeline_clarification(
    session: Session,
    *,
    job_id: UUID,
    question_id: str,
    answer_text: str,
    question_version: int | None = None,
) -> UserClarification:
    """Ответ + resolve + при необходимости повторный finalize (как в Mini App API)."""
    item = answer_clarification(
        session,
        question_id,
        answer_text=answer_text,
        question_version=question_version,
    )
    if item.processing_job_id != job_id:
        from app.errors import AppError, ErrorCategory

        raise AppError(
            code="CLARIFICATION_JOB_MISMATCH",
            message="Уточнение относится к другой задаче.",
            category=ErrorCategory.BUSINESS_VALIDATION,
            http_status=409,
            retryable=False,
        )
    item = resolve_clarification(session, question_id)
    enqueue_outbox_event(
        session,
        event_type="clarification.answered",
        idempotency_key=f"clarification-answered:{item.question_id}:{item.question_version}",
        payload={"question_id": item.question_id, "target_field": item.target_field},
        processing_job_id=item.processing_job_id,
    )
    job = session.get(ProcessingJob, job_id)
    if job is not None:
        maybe_enqueue_finalize_if_matching(session, job)
    session.commit()
    return item
