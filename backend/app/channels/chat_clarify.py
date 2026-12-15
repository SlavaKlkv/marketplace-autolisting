"""Общая сессионная модель уточнений чата (товар / роль поля)."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from uuid import UUID


class ClarificationKind(StrEnum):
    """Типы уточнений в Telegram-сессии."""

    PRODUCT_LISTING = "product_listing"
    FIELD_ROLE = "field_role"


@dataclass(slots=True)
class PendingClarification:
    """Отложенный текст до ответа пользователя на уточнение."""

    kind: ClarificationKind
    token: str
    text: str
    job_id: UUID | None = None
    ambiguous_token: str | None = None
