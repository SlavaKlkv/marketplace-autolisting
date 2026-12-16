"""Пользовательские правки карточки → новая PENDING-версия."""

from __future__ import annotations

import copy
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from sqlalchemy.orm import Session

from app.agents.card_content import ORIGIN_USER
from app.domain.card_fingerprint import card_fingerprint
from app.domain.normalization import format_money_amount, normalize_currency, parse_decimal_amount
from app.logging_config import get_logger
from app.providers.fx import SnapshotExchangeRates
from app.services.card_versioning.errors import business_error
from app.services.card_versioning.queries import assert_expected, current_locales, get_latest_card
from app.services.card_versioning.types import EDITABLE_TEXT_FIELDS, VersionResult
from app.services.card_versioning.versions import spawn_version
from app.services.localization import detect_language, is_translatable_attribute, price_display

logger = get_logger(__name__)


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
    return {"amount": format_money_amount(amount, currency), "currency": currency}


@dataclass(slots=True)
class _EditState:
    """Изменяемые в ходе правки части payload карточки."""

    payload: dict[str, Any]
    fields: dict[str, Any]
    origins: dict[str, str]
    baselines: dict[str, dict[str, Any]]
    changed_attributes: dict[str, str]
    changed_text_fields: dict[str, str]


def _apply_attribute_edit(state: _EditState, key: Any, attr_value: Any) -> None:
    """Правка одного ключа атрибутов с отслеживанием origin и baseline."""
    attributes: dict[str, Any] = state.fields.setdefault("attributes", {})
    key_str = str(key)
    prev_attr = _normalize_text_value(attributes.get(key_str))
    cleaned = "" if attr_value is None else str(attr_value).strip()
    if cleaned:
        attributes[key_str] = cleaned
    else:
        attributes.pop(key_str, None)
    if cleaned != prev_attr:
        state.changed_attributes[key_str] = cleaned
    _apply_origin_with_baseline(
        state.origins,
        state.baselines,
        f"attributes.{key_str}",
        prev_value=prev_attr,
        new_value=cleaned,
    )


def _apply_field_edits(state: _EditState, field_edits: dict[str, Any]) -> None:
    """Применяет field_edits (текстовые поля и атрибуты) к state."""
    for name, value in field_edits.items():
        if name == "attributes" and isinstance(value, dict):
            for key, attr_value in value.items():
                _apply_attribute_edit(state, key, attr_value)
        elif name in EDITABLE_TEXT_FIELDS:
            prev_text = _normalize_text_value(state.fields.get(name))
            state.fields[name] = value
            new_text = _normalize_text_value(value)
            if name in ("title", "description") and new_text != prev_text:
                state.changed_text_fields[name] = str(new_text)
            _apply_origin_with_baseline(
                state.origins,
                state.baselines,
                name,
                prev_value=prev_text,
                new_value=new_text,
            )
        else:
            raise business_error("UNKNOWN_FIELD", f"Поле {name!r} нельзя редактировать.", 422)


def _apply_price_and_category(
    state: _EditState,
    *,
    price: dict[str, Any] | None,
    clear_price: bool,
    category: dict[str, Any] | None,
) -> None:
    """Применяет правку цены/категории к state."""
    if price is not None:
        prev_price = _normalize_price_value(state.payload.get("price"))
        validated_price = validate_price(price)
        state.payload["price"] = validated_price
        _apply_origin_with_baseline(
            state.origins,
            state.baselines,
            "price",
            prev_value=prev_price,
            new_value=_normalize_price_value(validated_price),
        )
    elif clear_price:
        prev_price = _normalize_price_value(state.payload.get("price"))
        state.payload["price"] = None
        _apply_origin_with_baseline(
            state.origins,
            state.baselines,
            "price",
            prev_value=prev_price,
            new_value=None,
        )
    if category is not None:
        prev_category = _normalize_category_value(state.payload.get("category"))
        next_category: dict[str, Any] = {
            "code": str(category["code"]),
            "path": str(category.get("path") or category["code"]),
        }
        if isinstance(category.get("suggestions"), list):
            next_category["suggestions"] = category["suggestions"]
        state.payload["category"] = next_category
        _apply_origin_with_baseline(
            state.origins,
            state.baselines,
            "category",
            prev_value=prev_category,
            new_value=_normalize_category_value(next_category),
        )


def _apply_locale_text_edits(
    item: dict[str, Any],
    item_fields: dict[str, Any],
    pending: dict[str, Any],
    *,
    item_locale: str,
    locale_edits: dict[str, dict[str, Any]],
    changed_locale_texts: dict[str, tuple[str, str]],
) -> None:
    """Текст title/description конкретной локали либо pending-переводы для остальных."""
    loc_edits = locale_edits.get(item_locale)
    if loc_edits:
        for key in ("title", "description"):
            if key in loc_edits:
                item[key] = loc_edits[key]
                pending.pop(key, None)
        item_fields["user_edited"] = True
        return
    for key, (text_val, src_loc) in changed_locale_texts.items():
        if text_val.strip():
            pending[key] = {"text": text_val, "source_locale": src_loc}
        else:
            pending.pop(key, None)


def _apply_locale_attribute_edits(
    item_fields: dict[str, Any],
    pending: dict[str, Any],
    *,
    item_locale: str,
    changed_attributes: dict[str, str],
    source_locale_for_edits: str | None,
) -> None:
    """Убирает изменённые атрибуты из локали и ставит pending-переводы для переводимых."""
    if not changed_attributes:
        return
    raw_loc_attrs = item_fields.get("attributes")
    loc_attrs = dict(raw_loc_attrs) if isinstance(raw_loc_attrs, dict) else None
    for attr_key, attr_val in changed_attributes.items():
        if loc_attrs is not None:
            loc_attrs.pop(attr_key, None)
        pending_key = f"attr:{attr_key}"
        if attr_val and is_translatable_attribute(attr_key, attr_val):
            src_loc = source_locale_for_edits or detect_language(attr_val)
            if item_locale != src_loc:
                pending[pending_key] = {"text": attr_val, "source_locale": src_loc}
            else:
                pending.pop(pending_key, None)
        else:
            pending.pop(pending_key, None)
    if loc_attrs is not None:
        if loc_attrs:
            item_fields["attributes"] = loc_attrs
        else:
            item_fields.pop("attributes", None)


def _category_suggestion_entries(payload: dict[str, Any]) -> list[dict[str, Any]]:
    """Словари-варианты категории из `payload.category.suggestions`."""
    category = payload.get("category")
    if not isinstance(category, dict):
        return []
    raw = category.get("suggestions")
    if not isinstance(raw, (list, tuple)):
        return []
    return [item for item in raw if isinstance(item, dict)]


def _apply_locale_category_suggestions(
    item_fields: dict[str, Any],
    pending: dict[str, Any],
    *,
    item_locale: str,
    source_locale_for_edits: str | None,
    payload: dict[str, Any],
) -> None:
    """Сбрасывает кеш переведённых вариантов категории и ставит для них pending-переводы."""
    item_fields.pop("category_suggestions", None)
    for key in list(pending):
        if key.startswith("category_suggestion:"):
            pending.pop(key, None)
    for idx, item in enumerate(_category_suggestion_entries(payload)):
        path = str(item.get("path") or "").strip()
        if not path:
            continue
        src_loc = source_locale_for_edits or detect_language(path)
        if src_loc and item_locale != src_loc:
            pending[f"category_suggestion:{idx}"] = {"text": path, "source_locale": src_loc}


def _apply_locale_price_category(
    item_fields: dict[str, Any],
    pending: dict[str, Any],
    *,
    item_locale: str,
    changed_category_path: str | None,
    source_locale_for_edits: str | None,
    payload: dict[str, Any],
    snapshot: SnapshotExchangeRates | None,
    price_changed: bool,
    category_changed: bool,
) -> None:
    """Пересчёт price_display и pending-перевод пути категории для локали."""
    if price_changed:
        item_fields["price_display"] = price_display(payload.get("price"), item_locale, snapshot)
    if not category_changed:
        return
    item_fields.pop("category_path", None)
    if changed_category_path:
        src_loc = source_locale_for_edits or detect_language(changed_category_path)
        if item_locale != src_loc:
            pending["category_path"] = {"text": changed_category_path, "source_locale": src_loc}
        else:
            pending.pop("category_path", None)
    else:
        pending.pop("category_path", None)
    _apply_locale_category_suggestions(
        item_fields,
        pending,
        item_locale=item_locale,
        source_locale_for_edits=source_locale_for_edits,
        payload=payload,
    )


def _update_locale_item(
    item: dict[str, Any],
    *,
    item_locale: str,
    locale_edits: dict[str, dict[str, Any]],
    changed_locale_texts: dict[str, tuple[str, str]],
    changed_attributes: dict[str, str],
    source_locale_for_edits: str | None,
    changed_category_path: str | None,
    payload: dict[str, Any],
    snapshot: SnapshotExchangeRates | None,
    price_changed: bool,
    category_changed: bool,
) -> None:
    """Применяет правку к одной строке локали, обновляя pending_translations."""
    item_fields: dict[str, Any] = item["fields"]
    raw_pending = item_fields.get("pending_translations")
    pending: dict[str, Any] = dict(raw_pending) if isinstance(raw_pending, dict) else {}
    _apply_locale_text_edits(
        item,
        item_fields,
        pending,
        item_locale=item_locale,
        locale_edits=locale_edits,
        changed_locale_texts=changed_locale_texts,
    )
    _apply_locale_attribute_edits(
        item_fields,
        pending,
        item_locale=item_locale,
        changed_attributes=changed_attributes,
        source_locale_for_edits=source_locale_for_edits,
    )
    _apply_locale_price_category(
        item_fields,
        pending,
        item_locale=item_locale,
        changed_category_path=changed_category_path,
        source_locale_for_edits=source_locale_for_edits,
        payload=payload,
        snapshot=snapshot,
        price_changed=price_changed,
        category_changed=category_changed,
    )
    if pending:
        item_fields["pending_translations"] = pending
    else:
        item_fields.pop("pending_translations", None)


@dataclass(slots=True)
class _LocaleEditPlan:
    """Производные от правки данные, одинаковые для всех строк локалей."""

    source_locale_for_edits: str | None
    changed_locale_texts: dict[str, tuple[str, str]]
    changed_category_path: str | None
    snapshot: SnapshotExchangeRates | None


def _changed_category_path(category: dict[str, Any] | None) -> str | None:
    """Непустой путь изменённой категории (кроме UNCATEGORIZED)."""
    if category is None or str(category.get("code") or "").upper() == "UNCATEGORIZED":
        return None
    return str(category.get("path") or category.get("code") or "").strip() or None


def _build_locale_edit_plan(
    session: Session,
    current: Any,
    *,
    locale_edits: dict[str, dict[str, Any]],
    changed_text_fields: dict[str, str],
    price: dict[str, Any] | None,
    category: dict[str, Any] | None,
) -> _LocaleEditPlan:
    """Собирает производные от правки данные, общие для всех локалей."""
    # Курс читаем только при смене цены; при очистке цены price_display сбрасывается в None.
    snapshot = SnapshotExchangeRates.load_latest(session, current.processing_job_id) if price is not None else None
    source_locale_for_edits = next(iter(locale_edits), None)
    changed_locale_texts: dict[str, tuple[str, str]] = {}
    for loc_code, edits in locale_edits.items():
        for key in ("title", "description"):
            if key in edits:
                changed_locale_texts[key] = (str(edits[key] or ""), loc_code)
    for key, text_val in changed_text_fields.items():
        if key not in changed_locale_texts:
            changed_locale_texts[key] = (text_val, source_locale_for_edits or detect_language(text_val))
    return _LocaleEditPlan(
        source_locale_for_edits=source_locale_for_edits,
        changed_locale_texts=changed_locale_texts,
        changed_category_path=_changed_category_path(category),
        snapshot=snapshot,
    )


def _change_payload(
    field_edits: dict[str, Any],
    locale_edits: dict[str, dict[str, Any]],
    *,
    price: dict[str, Any] | None,
    clear_price: bool,
    category: dict[str, Any] | None,
    media: dict[str, Any] | None,
    actor: str | None,
) -> dict[str, Any]:
    """Метаданные изменения для новой версии карточки."""
    return {
        "actor": actor,
        "fields": sorted(field_edits.keys()),
        "locales": sorted(locale_edits.keys()),
        "price": price is not None,
        "clear_price": clear_price and price is None,
        "category": category is not None,
        "media": media is not None,
    }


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
    state = _EditState(
        payload=payload,
        fields=fields,
        origins=origins,
        baselines=baselines,
        changed_attributes={},
        changed_text_fields={},
    )
    _apply_field_edits(state, field_edits or {})
    _apply_price_and_category(state, price=price, clear_price=clear_price, category=category)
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

    plan = _build_locale_edit_plan(
        session,
        current,
        locale_edits=locale_edits,
        changed_text_fields=state.changed_text_fields,
        price=price,
        category=category,
    )
    for item in locales:
        _update_locale_item(
            item,
            item_locale=item["locale"],
            locale_edits=locale_edits,
            changed_locale_texts=plan.changed_locale_texts,
            changed_attributes=state.changed_attributes,
            source_locale_for_edits=plan.source_locale_for_edits,
            changed_category_path=plan.changed_category_path,
            payload=payload,
            snapshot=plan.snapshot,
            price_changed=price is not None or clear_price,
            category_changed=category is not None,
        )

    if not locales and (field_edits or locale_edits):
        # У карточки нет строк локалей — строим видимую строку из актуального payload,
        # иначе правка из чата/Mini App не попадёт в то, что показывает UI.
        from app.services.content_profile import default_content_profile
        from app.services.localization import build_locales

        try:
            built = build_locales(payload, profile=default_content_profile())
        except Exception as exc:  # noqa: BLE001 - сборка локалей не должна ломать правку
            logger.warning(
                "card_locales_rebuild_failed",
                card_id=str(card_id),
                version=current.version,
                error=str(exc),
            )
            built = []
        locales = list(built)
        logger.info(
            "card_locales_built_for_edit",
            card_id=str(card_id),
            version=current.version,
            locales_count=len(locales),
        )
        # build_locales читает payload.fields до применения правки, поэтому
        # переносим изменённые тексты в исходную строку локали вручную.
        original_row = next((item for item in locales if item.get("is_original")), None)
        if original_row is not None and fields:
            for key in ("title", "description"):
                if key in fields:
                    original_row[key] = fields[key]
            original_row.setdefault("fields", {})["user_edited"] = True

    if card_fingerprint(payload, locales) == current.fingerprint:
        logger.debug(
            "card_edit_noop",
            card_id=str(card_id),
            version=current.version,
            change_source=change_source,
        )
        return VersionResult(current, created=False)
    new = spawn_version(
        session,
        current,
        payload=payload,
        locales=locales,
        change_source=change_source,
        change_payload=_change_payload(
            field_edits or {},
            locale_edits,
            price=price,
            clear_price=clear_price,
            category=category,
            media=media,
            actor=actor,
        ),
    )
    logger.info(
        "card_edit_created_version",
        card_id=str(card_id),
        from_version=current.version,
        to_version=new.version,
        change_source=change_source,
        fields=sorted((field_edits or {}).keys()),
        locales=sorted(locale_edits.keys()),
    )
    return VersionResult(new, created=True)
