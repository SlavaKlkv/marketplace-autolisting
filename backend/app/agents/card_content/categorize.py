from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from app.agents.card_content.constants import GENERATED_TEXT_FIELDS, ORIGIN_USER
from app.agents.card_content.schemas import CategoryAssignment
from app.domain.card_fingerprint import to_jsonable
from app.services.content_profile import ContentProfileContract


def categorize(facts: Mapping[str, Any], profile: ContentProfileContract) -> CategoryAssignment:
    """Категория по внутренней схеме: правило с наибольшим числом совпавших ключевых слов."""
    haystack = " ".join(str(facts.get(key, "")) for key in ("title", "description", "category")).lower()
    best: tuple[int, CategoryAssignment] | None = None
    for rule in profile.config.categories:
        matched = [word for word in rule.keywords if word.lower() in haystack]
        if matched and (best is None or len(matched) > best[0]):
            best = (len(matched), CategoryAssignment(code=rule.code, path=rule.path, matched=matched))
    if best is not None:
        return best[1]
    fallback = profile.config.fallback_category
    return CategoryAssignment(code=fallback.code, path=fallback.path)


def changed_fact_keys(old: Mapping[str, Any], new: Mapping[str, Any]) -> set[str]:
    """Ключи фактов, значение которых добавлено, удалено или изменено."""
    return {key for key in set(old) | set(new) if to_jsonable(old.get(key)) != to_jsonable(new.get(key))}


def plan_regeneration(
    changed: set[str],
    profile: ContentProfileContract,
    origins: Mapping[str, str] | None = None,
) -> list[str]:
    """Поля, зависящие от изменившихся фактов; поля, правленые пользователем, не затрагиваются."""
    locked = {name for name, origin in (origins or {}).items() if origin == ORIGIN_USER}
    dependencies = profile.config.field_dependencies
    return [
        name
        for name in GENERATED_TEXT_FIELDS
        if name not in locked and changed.intersection(dependencies.get(name, []))
    ]
