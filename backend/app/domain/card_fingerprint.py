"""Канонический fingerprint содержимого карточки (основа блокировки устаревшего согласования)."""

from __future__ import annotations

import copy
from datetime import date, datetime
from decimal import Decimal
import hashlib
import json
from typing import Any
from uuid import UUID

# Диагностические ключи payload, не влияющие на то, что видит и подтверждает пользователь
_VOLATILE_PAYLOAD_KEYS = frozenset({"generation"})


def to_jsonable(value: Any) -> Any:
    """Приводит значение к JSON-совместимому виду без потери точности (`Decimal` → строка)."""
    if isinstance(value, Decimal):
        return format(value, "f")
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, datetime | date):
        return value.isoformat()
    if isinstance(value, dict):
        return {str(key): to_jsonable(item) for key, item in value.items()}
    if isinstance(value, list | tuple | set | frozenset):
        items = [to_jsonable(item) for item in value]
        return sorted(items, key=str) if isinstance(value, set | frozenset) else items
    return value


def canonical_json(value: Any) -> str:
    """Детерминированная сериализация: сортировка ключей, без пробелов, UTF-8 без экранирования."""
    return json.dumps(to_jsonable(value), sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def card_fingerprint(payload: dict[str, Any], locales: list[dict[str, Any]] | None = None) -> str:
    """SHA-256 от содержимого карточки и локализаций; любая правка поля или курса меняет значение."""
    stable = {key: value for key, value in payload.items() if key not in _VOLATILE_PAYLOAD_KEYS}
    ordered_locales = sorted(
        (copy.deepcopy(item) for item in (locales or [])),
        key=lambda item: str(item.get("locale", "")),
    )
    digest = hashlib.sha256(canonical_json({"payload": stable, "locales": ordered_locales}).encode("utf-8"))
    return digest.hexdigest()
