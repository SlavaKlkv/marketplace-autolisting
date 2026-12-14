"""Сквозной Optimistic Concurrency Control (If-Match / expected_versions) и ObservedCardGuard."""

from __future__ import annotations

from collections.abc import Mapping
import hashlib
import json
from typing import Any

from app.errors import AppError, ErrorCategory


class CardVersionConflictError(AppError):
    """Конфликт версий при конкурентном изменении карточки."""

    def __init__(self, card_id: str, expected: str, actual: str) -> None:
        super().__init__(
            code="card_version_conflict",
            message=(
                f"Карточка {card_id} была изменена другим оператором. "
                "Загрузите актуальное состояние перед повторным сохранением."
            ),
            category=ErrorCategory.BUSINESS_VALIDATION,
            http_status=409,
            retryable=False,
        )
        self.card_id = card_id
        self.expected = expected
        self.actual = actual


class CardVersionRequiredError(AppError):
    """Отсутствует обязательный токен версии (If-Match / expected_versions)."""

    def __init__(self, card_id: str) -> None:
        super().__init__(
            code="version_required",
            message=f"Передайте актуальную версию (If-Match / expected_versions) для карточки {card_id}.",
            category=ErrorCategory.BUSINESS_VALIDATION,
            http_status=428,
            retryable=False,
        )
        self.card_id = card_id


def compute_card_etag(card_id: str, version_number: int, payload: Mapping[str, Any] | None = None) -> str:
    """Вычисляет детерминированный ETag версии карточки."""
    canonical = json.dumps(
        {"card_id": card_id, "version_number": version_number, "payload": dict(payload or {})},
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
        default=str,
    )
    digest = hashlib.sha256(canonical.encode()).hexdigest()[:16]
    return f"v{version_number}:{digest}"


def parse_if_match(if_match: str | None) -> str | None:
    """Нормализует заголовок If-Match (снимает кавычки и префикс W/)."""
    if not if_match:
        return None
    cleaned = if_match.strip()
    if cleaned.startswith("W/"):
        cleaned = cleaned[2:].strip()
    return cleaned.strip('"') or None


class ObservedCardGuard:
    """Отслеживает прочитанные снимки карточек и валидирует expected_versions перед записью."""

    def __init__(self, expected_versions: Mapping[str, str] | None = None) -> None:
        self._observed: dict[str, str] = {}
        self._expected: dict[str, str] | None = (
            {str(k): str(v) for k, v in expected_versions.items()} if expected_versions is not None else None
        )
        self._validated: set[str] = set()

    def observe(self, card_id: str, version_number: int, payload: Mapping[str, Any] | None = None) -> str:
        """Запоминает снимок версии карточки и возвращает её ETag."""
        etag = compute_card_etag(card_id, version_number, payload)
        self._observed[card_id] = etag
        return etag

    def snapshot_versions(self) -> dict[str, str]:
        """Возвращает словарь наблюдаемых версий (card_id -> etag) для передачи в preview/apply."""
        return dict(sorted(self._observed.items()))

    def validate(
        self, card_id: str, actual_version_number: int, actual_payload: Mapping[str, Any] | None = None
    ) -> None:
        """Проверяет соответствие текущей версии карточки ожидаемому ETag."""
        if self._expected is None or card_id in self._validated:
            return
        expected = self._expected.get(card_id)
        if not expected:
            raise CardVersionRequiredError(card_id)
        actual = compute_card_etag(card_id, actual_version_number, actual_payload)
        if expected != actual:
            raise CardVersionConflictError(card_id, expected=expected, actual=actual)
        self._validated.add(card_id)
