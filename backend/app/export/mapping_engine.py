"""Применение ListingMapping к карточкам: детерминированный payload площадки."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.export.mapping_config import (
    _LOCALE_PLACEHOLDER,
    PAYLOAD_SCHEMA,
    UNCLASSIFIED,
    ListingMapping,
    Transform,
)


class ExportCard(BaseModel):
    """Неизменяемое представление ProductCard, достаточное для экспорта и mapping."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    card_id: UUID
    version: int = Field(ge=1)
    fingerprint: str
    approval_status: str = "PENDING"
    category_code: str | None = None
    category_path: str | None = None
    payload: dict[str, Any] = Field(default_factory=dict)
    locales: dict[str, dict[str, Any]] = Field(default_factory=dict)

    def view(self) -> dict[str, Any]:
        """Словарь, по которому резолвятся dotted-пути `source` из правил mapping."""
        return {
            "card_id": str(self.card_id),
            "version": self.version,
            "fingerprint": self.fingerprint,
            "approval_status": self.approval_status,
            "category_code": self.category_code,
            "category_path": self.category_path,
            "payload": self.payload,
            "locales": self.locales,
        }


def resolve_group(mapping: ListingMapping, category_code: str | None) -> str:
    """Группа категории: пустой или не описанный в category_map код попадает в UNCLASSIFIED."""
    code = (category_code or "").strip()
    if not code:
        return UNCLASSIFIED
    category_map = mapping.config.category_map
    if category_map and code not in category_map:
        return UNCLASSIFIED
    return code


def _dig(data: Any, path: str) -> Any:
    """Достаёт значение по dotted-пути из вложенных словарей; отсутствие даёт None."""
    current = data
    for part in path.split("."):
        if not isinstance(current, Mapping) or part not in current:
            return None
        current = current[part]
    return current


def _is_blank(value: Any) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def _resolve_source(view: Mapping[str, Any], source: str, locales: Sequence[str]) -> Any:
    """Резолвит источник; для `{locale}` перебирает локали по приоритету до первого непустого значения."""
    if _LOCALE_PLACEHOLDER not in source:
        return _dig(view, source)
    for locale in locales:
        value = _dig(view, source.replace(_LOCALE_PLACEHOLDER, locale))
        if not _is_blank(value):
            return value
    return None


def _apply_transform(value: Any, transform: Transform) -> Any:
    """Приводит значение к JSON-безопасному виду; Decimal сериализуются строкой без потери точности."""
    if transform == "none":
        return str(value) if isinstance(value, Decimal) else value
    if transform == "decimal2":
        try:
            amount = Decimal(str(value).strip())
        except InvalidOperation as exc:
            raise ValueError(f"не число: {value!r}") from exc
        if not amount.is_finite():
            raise ValueError(f"не конечное число: {value!r}")
        return str(amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
    if transform == "int":
        try:
            return int(Decimal(str(value).strip()))
        except InvalidOperation as exc:
            raise ValueError(f"не целое число: {value!r}") from exc
    text = str(value)
    if transform == "strip":
        return text.strip()
    if transform == "upper":
        return text.upper()
    if transform == "lower":
        return text.lower()
    return text


def _issue(code: str, field: str, severity: str) -> dict[str, str]:
    return {"code": code, "field": field, "severity": severity}


def _map_card(mapping: ListingMapping, card: ExportCard, locales: Sequence[str]) -> dict[str, Any]:
    """Формирует элемент payload для одной карточки с перечнем проблем валидации."""
    cfg = mapping.config
    view = card.view()
    listing: dict[str, Any] = {}
    issues: list[dict[str, str]] = []
    for rule in cfg.fields:
        raw = _resolve_source(view, rule.source, locales) if rule.source else None
        if _is_blank(raw):
            raw = rule.default
        if _is_blank(raw):
            listing[rule.target] = None
            if rule.required:
                issues.append(_issue("REQUIRED_FIELD_MISSING", rule.target, "ERROR"))
            continue
        try:
            value = _apply_transform(raw, rule.transform)
        except ValueError:
            listing[rule.target] = None
            issues.append(_issue("INVALID_VALUE", rule.target, "ERROR"))
            continue
        if rule.max_length is not None and isinstance(value, str) and len(value) > rule.max_length:
            value = value[: rule.max_length]
            issues.append(_issue("VALUE_TRUNCATED", rule.target, "WARNING"))
        listing[rule.target] = value

    group = resolve_group(mapping, card.category_code)
    if group == UNCLASSIFIED:
        issues.append(_issue("CATEGORY_UNCLASSIFIED", "category_code", "WARNING"))
    external_category = cfg.category_map.get(group, cfg.external_category_id)
    return {
        "card_id": str(card.card_id),
        "card_version": card.version,
        "card_fingerprint": card.fingerprint,
        "approval_status": card.approval_status,
        "group": group,
        "external_category_id": external_category,
        "ready": not any(i["severity"] == "ERROR" for i in issues),
        "issues": issues,
        "listing": listing,
    }


def _locale_chain(mapping: ListingMapping, locale: str | None) -> list[str]:
    """Приоритет локалей без повторов: запрошенная, локаль mapping, fallback."""
    chain: list[str] = []
    for item in [locale, mapping.config.locale, *mapping.config.fallback_locales]:
        if item and item not in chain:
            chain.append(item)
    return chain


def apply_mapping(
    mapping: ListingMapping,
    cards: Iterable[ExportCard],
    *,
    locale: str | None = None,
    currency_code: str | None = None,
) -> dict[str, Any]:
    """Применяет mapping к карточкам и возвращает детерминированный payload площадки.

    Порядок элементов не зависит от порядка входа: сначала именованные группы по алфавиту,
    затем UNCLASSIFIED, внутри группы — по card_id и версии.
    """
    chain = _locale_chain(mapping, locale)
    items = [_map_card(mapping, card, chain) for card in cards]
    items.sort(key=lambda it: (it["group"] == UNCLASSIFIED, it["group"], it["card_id"], it["card_version"]))
    return {
        "schema": PAYLOAD_SCHEMA,
        "mapping": mapping.descriptor(),
        "locale": chain[0],
        "currency_code": (currency_code or mapping.config.currency_code).upper(),
        "items": items,
    }
