"""Восстановление всей версии или отдельных полей (включая курсы FX) из истории карточки."""

from __future__ import annotations

import copy
from typing import Any
from uuid import UUID

from sqlalchemy.orm import Session

from app.domain.card_fingerprint import card_fingerprint
from app.services.card_versioning.errors import stale_approval_error
from app.services.card_versioning.queries import current_locales, get_card_version, get_latest_card
from app.services.card_versioning.types import VersionResult
from app.services.card_versioning.versions import spawn_version

_LOCALE_TOP_FIELDS = frozenset({"title", "description"})
_LOCALE_EXTRA_FIELDS = frozenset({"short_description", "bullets"})


def _copy_payload_key(target: dict[str, Any], source: dict[str, Any], key: str) -> None:
    """Копирует ключ из исходного payload (и вложенного payload['fields']) или удаляет его."""
    if key in source:
        target[key] = copy.deepcopy(source[key])
    else:
        target.pop(key, None)
    src_fields = source.get("fields")
    if isinstance(src_fields, dict):
        tgt_fields = target.get("fields")
        if not isinstance(tgt_fields, dict):
            tgt_fields = {}
            target["fields"] = tgt_fields
        if key in src_fields:
            tgt_fields[key] = copy.deepcopy(src_fields[key])
        else:
            tgt_fields.pop(key, None)


def _sync_locale_field(
    locales: list[dict[str, Any]],
    source_by_locale: dict[str, dict[str, Any]],
    field: str,
    locale: str | None,
) -> None:
    """Копирует локализованное поле (title/description/short_description/bullets/price_display)."""
    for item in locales:
        code = item["locale"]
        if locale is not None and code != locale:
            continue
        src_item = source_by_locale.get(code)
        if src_item is None:
            continue
        if field in _LOCALE_TOP_FIELDS:
            item[field] = src_item.get(field)
        elif field in _LOCALE_EXTRA_FIELDS:
            src_fields = src_item.get("fields") or {}
            target_fields = item.setdefault("fields", {})
            if field in src_fields:
                target_fields[field] = copy.deepcopy(src_fields[field])
            else:
                target_fields.pop(field, None)
        elif field in {"fx", "price"}:
            src_fields = src_item.get("fields") or {}
            target_fields = item.setdefault("fields", {})
            if "price_display" in src_fields:
                target_fields["price_display"] = copy.deepcopy(src_fields["price_display"])
            elif field == "price" and "price_display" in target_fields:
                target_fields.pop("price_display", None)


def restore_card_version(
    session: Session,
    card_id: UUID,
    *,
    source_version: int,
    expected_version: int | None = None,
    expected_fingerprint: str | None = None,
    fields: list[str] | None = None,
    locale: str | None = None,
    actor: str | None = None,
) -> VersionResult:
    """Подставляет в актуальную карточку всю историческую версию или выбранные поля (включая курсы FX)."""
    current = get_latest_card(session, card_id)
    if expected_version is not None and current.version != expected_version:
        raise stale_approval_error()
    if expected_fingerprint is not None and current.fingerprint != expected_fingerprint:
        raise stale_approval_error()

    source = get_card_version(session, card_id, source_version)
    source_locales = current_locales(session, source)

    if not fields:
        payload = copy.deepcopy(source.payload)
        locales = copy.deepcopy(source_locales)
        restored_fields = ["all"]
    else:
        payload = copy.deepcopy(current.payload)
        locales = current_locales(session, current)
        source_by_locale = {item["locale"]: item for item in source_locales}
        restored_fields = list(dict.fromkeys(fields))
        for field in restored_fields:
            _copy_payload_key(payload, source.payload, field)
            if field in _LOCALE_TOP_FIELDS or field in _LOCALE_EXTRA_FIELDS or field in {"fx", "price"}:
                _sync_locale_field(locales, source_by_locale, field, locale if field not in {"fx", "price"} else None)

    if card_fingerprint(payload, locales) == current.fingerprint:
        return VersionResult(current, created=False)

    new = spawn_version(
        session,
        current,
        payload=payload,
        locales=locales,
        change_source="RESTORE",
        change_payload={
            "actor": actor,
            "restored_from_version": source_version,
            "fields": restored_fields,
            "locale": locale,
        },
    )
    return VersionResult(new, created=True)
