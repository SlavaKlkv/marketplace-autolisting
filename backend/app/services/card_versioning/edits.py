"""Пользовательские правки карточки → новая PENDING-версия."""

from __future__ import annotations

import copy
from typing import Any
from uuid import UUID

from sqlalchemy.orm import Session

from app.agents.card_content import ORIGIN_USER
from app.domain.card_fingerprint import card_fingerprint
from app.domain.normalization import normalize_currency, parse_decimal_amount
from app.providers.fx import SnapshotExchangeRates
from app.services.card_versioning.errors import business_error
from app.services.card_versioning.queries import assert_expected, current_locales, get_latest_card
from app.services.card_versioning.types import EDITABLE_TEXT_FIELDS, VersionResult
from app.services.card_versioning.versions import spawn_version
from app.services.localization import price_display


def _normalize_text_value(value: Any) -> Any:
    """Нормализует текстовое поле или список строк для сравнения с baseline."""
    if value is None:
        return ""
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()]
    return str(value).strip()


def _normalize_price_value(raw: Any) -> dict[str, str] | None:
    """Нормализует цену (число без хвостовых нулей + валюта) для сравнения с baseline."""
    if not isinstance(raw, dict):
        return None
    amount = parse_decimal_amount(raw.get("amount"))
    currency = normalize_currency(raw.get("currency"))
    if amount is None or currency is None:
        return None
    normalized_amount = format(amount.normalize(), "f")
    if "." in normalized_amount:
        normalized_amount = normalized_amount.rstrip("0").rstrip(".")
    return {"amount": normalized_amount, "currency": currency}


def _normalize_category_value(raw: Any) -> str:
    """Нормализует категорию по отображаемому пути для сравнения с baseline."""
    if not isinstance(raw, dict):
        return ""
    if str(raw.get("code") or "").upper() == "UNCATEGORIZED":
        return ""
    return str(raw.get("path") or raw.get("code") or "").strip()


def _apply_origin_with_baseline(
    origins: dict[str, str],
    baselines: dict[str, dict[str, Any]],
    origin_key: str,
    *,
    prev_value: Any,
    new_value: Any,
) -> None:
    """Обновляет origin поля: при возврате к baseline восстанавливает предыдущий статус."""
    if origin_key in baselines:
        baseline = baselines[origin_key]
        if new_value == baseline.get("value"):
            prev_origin = baseline.get("origin")
            if isinstance(prev_origin, str) and prev_origin:
                origins[origin_key] = prev_origin
            else:
                origins.pop(origin_key, None)
            baselines.pop(origin_key, None)
        else:
            origins[origin_key] = ORIGIN_USER
        return

    if new_value == prev_value:
        return

    prev_origin = origins.get(origin_key)
    if prev_origin != ORIGIN_USER:
        baselines[origin_key] = {"value": prev_value, "origin": prev_origin}
    origins[origin_key] = ORIGIN_USER


def validate_price(raw: Any) -> dict[str, str]:
    """Проверяет цену: сумма + ISO 4217."""
    amount = parse_decimal_amount(raw.get("amount") if isinstance(raw, dict) else None)
    currency = normalize_currency(raw.get("currency") if isinstance(raw, dict) else None)
    if amount is None or currency is None:
        raise business_error("INVALID_PRICE", "Цена должна содержать сумму и код валюты ISO 4217.", 422)
    return {"amount": format(amount, "f"), "currency": currency}


def edit_card(
    session: Session,
    card_id: UUID,
    *,
    field_edits: dict[str, Any] | None = None,
    locale_edits: dict[str, dict[str, Any]] | None = None,
    price: dict[str, Any] | None = None,
    clear_price: bool = False,
    category: dict[str, Any] | None = None,
    media: dict[str, Any] | None = None,
    expected_version: int | None = None,
    expected_fingerprint: str | None = None,
    actor: str | None = None,
    change_source: str = "USER_EDIT",
) -> VersionResult:
    """Применяет правку и создаёт новую PENDING-версию; правка без изменений версию не создаёт."""
    current = get_latest_card(session, card_id)
    assert_expected(current, expected_version, expected_fingerprint)
    payload = copy.deepcopy(current.payload)
    fields: dict[str, Any] = payload.setdefault("fields", {})
    origins: dict[str, str] = payload.setdefault("field_origins", {})
    raw_baselines = payload.get("field_origin_baselines")
    baselines: dict[str, dict[str, Any]] = dict(raw_baselines) if isinstance(raw_baselines, dict) else {}
    for name, value in (field_edits or {}).items():
        if name == "attributes" and isinstance(value, dict):
            attributes: dict[str, Any] = fields.setdefault("attributes", {})
            for key, attr_value in value.items():
                key_str = str(key)
                prev_attr = _normalize_text_value(attributes.get(key_str))
                cleaned = "" if attr_value is None else str(attr_value).strip()
                if cleaned:
                    attributes[key_str] = cleaned
                else:
                    attributes.pop(key_str, None)
                _apply_origin_with_baseline(
                    origins,
                    baselines,
                    f"attributes.{key_str}",
                    prev_value=prev_attr,
                    new_value=cleaned,
                )
        elif name in EDITABLE_TEXT_FIELDS:
            prev_text = _normalize_text_value(fields.get(name))
            fields[name] = value
            _apply_origin_with_baseline(
                origins,
                baselines,
                name,
                prev_value=prev_text,
                new_value=_normalize_text_value(value),
            )
        else:
            raise business_error("UNKNOWN_FIELD", f"Поле {name!r} нельзя редактировать.", 422)
    if price is not None:
        prev_price = _normalize_price_value(payload.get("price"))
        validated_price = validate_price(price)
        payload["price"] = validated_price
        _apply_origin_with_baseline(
            origins,
            baselines,
            "price",
            prev_value=prev_price,
            new_value=_normalize_price_value(validated_price),
        )
    elif clear_price:
        prev_price = _normalize_price_value(payload.get("price"))
        payload["price"] = None
        _apply_origin_with_baseline(
            origins,
            baselines,
            "price",
            prev_value=prev_price,
            new_value=None,
        )
    if category is not None:
        prev_category = _normalize_category_value(payload.get("category"))
        next_category = {
            "code": str(category["code"]),
            "path": str(category.get("path") or category["code"]),
        }
        payload["category"] = next_category
        _apply_origin_with_baseline(
            origins,
            baselines,
            "category",
            prev_value=prev_category,
            new_value=_normalize_category_value(next_category),
        )
    if baselines:
        payload["field_origin_baselines"] = baselines
    else:
        payload.pop("field_origin_baselines", None)
    if media is not None:
        payload["media"] = {"primary": media.get("primary"), "excluded": list(media.get("excluded") or [])}

    locales = current_locales(session, current)
    locale_edits = locale_edits or {}
    unknown_locales = set(locale_edits) - {item["locale"] for item in locales}
    if unknown_locales:
        raise business_error("UNKNOWN_LOCALE", f"Локаль не найдена: {sorted(unknown_locales)}", 422)

    # Курс читаем только при смене цены; при очистке цены price_display сбрасывается в None.
    snapshot = SnapshotExchangeRates.load_latest(session, current.processing_job_id) if price is not None else None
    for item in locales:
        edits = locale_edits.get(item["locale"])
        if edits:
            for key in ("title", "description"):
                if key in edits:
                    item[key] = edits[key]
            item["fields"]["user_edited"] = True
        if price is not None or clear_price:
            item["fields"]["price_display"] = price_display(payload.get("price"), item["locale"], snapshot)
        if category is not None:
            item["fields"].pop("category_path", None)

    if card_fingerprint(payload, locales) == current.fingerprint:
        return VersionResult(current, created=False)
    new = spawn_version(
        session,
        current,
        payload=payload,
        locales=locales,
        change_source=change_source,
        change_payload={
            "actor": actor,
            "fields": sorted((field_edits or {}).keys()),
            "locales": sorted(locale_edits.keys()),
            "price": price is not None,
            "clear_price": clear_price and price is None,
            "category": category is not None,
            "media": media is not None,
        },
    )
    return VersionResult(new, created=True)
