"""Предварительная Marketplace Listing Readiness: чек-лист готовности карточки до выбора площадки."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from pydantic import BaseModel, Field

from app.services.content_profile import ContentProfileContract


class ReadinessCheck(BaseModel):
    """Одна проверка готовности.

    `code` — машинный идентификатор (`field:title`, `locales`, `media`, `clarifications`,
    `approval`), `params` — параметры шаблона для локализации на стороне API/клиента,
    `message` — человекочитаемый текст (по умолчанию на `ru`).
    """

    code: str
    ok: bool
    message: str
    params: dict[str, Any] = Field(default_factory=dict)


class ReadinessReport(BaseModel):
    """Итог предварительной готовности: карточка готова, только если все проверки пройдены."""

    ready: bool
    checks: list[ReadinessCheck]


def compute_readiness(
    *,
    payload: dict[str, Any],
    category_code: str | None,
    locales: Sequence[dict[str, Any]],
    media_count: int,
    open_blocking_clarifications: int,
    approval_current: bool,
    profile: ContentProfileContract,
) -> ReadinessReport:
    """Проверяет обязательные поля профиля, локали, медиа, уточнения и актуальность подтверждения."""
    rules = profile.config.readiness
    fields = payload.get("fields") or {}
    fallback_code = profile.config.fallback_category.code
    present = {
        "title": bool(fields.get("title")),
        "description": bool(fields.get("description")),
        "price": bool(payload.get("price")),
        "category": bool(category_code) and category_code != fallback_code,
    }
    checks = []
    for name in rules.required_fields:
        ok = present.get(name, bool(fields.get(name)))
        checks.append(
            ReadinessCheck(
                code=f"field:{name}",
                ok=ok,
                message=f"Обязательное поле «{name}» {'заполнено' if ok else 'не заполнено'}",
                params={"field": name},
            )
        )
    has_titled_locale = any(item.get("title") for item in locales)
    untranslated_titles = [
        str(item["locale"]) for item in locales if "title" in (item.get("fields") or {}).get("translation_issues", [])
    ]
    locales_ok = has_titled_locale and not untranslated_titles
    checks.append(
        ReadinessCheck(
            code="locales",
            ok=locales_ok,
            message=(
                "Все локали заполнены"
                if locales_ok
                else "; ".join(
                    part
                    for part in (
                        "Нет заполненных локалей карточки" if not has_titled_locale else "",
                        f"Не переведено название для локалей: {', '.join(untranslated_titles)}"
                        if untranslated_titles
                        else "",
                    )
                    if part
                )
            ),
            params={
                "has_titled_locale": has_titled_locale,
                "untranslated": untranslated_titles,
            },
        )
    )
    excluded = set((payload.get("media") or {}).get("excluded") or [])
    usable_media = max(media_count - len(excluded), 0)
    checks.append(
        ReadinessCheck(
            code="media",
            ok=usable_media >= rules.min_media,
            message=f"Медиа: {usable_media} из {rules.min_media} необходимых",
            params={"have": usable_media, "need": rules.min_media},
        )
    )
    checks.append(
        ReadinessCheck(
            code="clarifications",
            ok=open_blocking_clarifications == 0,
            message=(
                "Нет открытых блокирующих уточнений"
                if open_blocking_clarifications == 0
                else f"Открытых блокирующих уточнений: {open_blocking_clarifications}"
            ),
            params={"count": open_blocking_clarifications},
        )
    )
    checks.append(
        ReadinessCheck(
            code="approval",
            ok=approval_current,
            message=(
                "Действующее подтверждение текущей версии" if approval_current else "Текущая версия не подтверждена"
            ),
            params={"ok": approval_current},
        )
    )
    return ReadinessReport(ready=all(check.ok for check in checks), checks=checks)
