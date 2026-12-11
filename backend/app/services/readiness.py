"""Предварительная Marketplace Listing Readiness: чек-лист готовности карточки до выбора площадки."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from pydantic import BaseModel

from app.services.content_profile import ContentProfileContract


class ReadinessCheck(BaseModel):
    """Одна проверка готовности."""

    code: str
    ok: bool
    message: str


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
            )
        )
    missing_locales = [
        loc
        for loc in profile.config.locales
        if not any(item["locale"] == loc and item.get("title") for item in locales)
    ]
    untranslated_titles = [
        str(item["locale"]) for item in locales if "title" in (item.get("fields") or {}).get("translation_issues", [])
    ]
    checks.append(
        ReadinessCheck(
            code="locales",
            ok=not missing_locales and not untranslated_titles,
            message="Все локали заполнены"
            if not missing_locales and not untranslated_titles
            else "; ".join(
                part
                for part in (
                    f"Нет заголовка для локалей: {', '.join(missing_locales)}" if missing_locales else "",
                    f"Не переведено название для локалей: {', '.join(untranslated_titles)}"
                    if untranslated_titles
                    else "",
                )
                if part
            ),
        )
    )
    excluded = set((payload.get("media") or {}).get("excluded") or [])
    usable_media = max(media_count - len(excluded), 0)
    checks.append(
        ReadinessCheck(
            code="media",
            ok=usable_media >= rules.min_media,
            message=f"Медиа: {usable_media} из {rules.min_media} необходимых",
        )
    )
    checks.append(
        ReadinessCheck(
            code="clarifications",
            ok=open_blocking_clarifications == 0,
            message="Нет открытых блокирующих уточнений"
            if open_blocking_clarifications == 0
            else f"Открытых блокирующих уточнений: {open_blocking_clarifications}",
        )
    )
    checks.append(
        ReadinessCheck(
            code="approval",
            ok=approval_current,
            message="Действующее подтверждение текущей версии"
            if approval_current
            else "Текущая версия не подтверждена",
        )
    )
    return ReadinessReport(ready=all(check.ok for check in checks), checks=checks)
