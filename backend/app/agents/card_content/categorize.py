from __future__ import annotations

from collections.abc import Mapping
import logging
import re
from typing import Any
from uuid import UUID, uuid4

import httpx
from pydantic import ValidationError

from app.agents.card_content.constants import (
    DEFAULT_FACT_ORIGIN,
    GENERATED_TEXT_FIELDS,
    ORIGIN_DETERMINISTIC,
    ORIGIN_EXTERNAL_WEB,
    ORIGIN_GENERATED,
    ORIGIN_USER,
)
from app.agents.card_content.schemas import CategoryAssignment, CategorySuggestion, GeneratedCategory
from app.domain.card_fingerprint import to_jsonable
from app.enrichment.safe_enrichment import SafeEnrichmentService
from app.providers.contracts import ModelProvider
from app.schemas.enums import EnrichmentMode
from app.services.content_profile import ContentProfileContract

logger = logging.getLogger(__name__)

CATEGORY_FIELD_ALIASES: dict[str, tuple[str, ...]] = {
    "category": (
        "категория",
        "раздел",
        "тип товара",
        "группа",
        "category",
        "breadcrumb",
        "department",
        "product type",
        "类别",
        "分类",
    ),
}

_LOCALE_NAMES: dict[str, str] = {
    "ru": "русском языке (ru)",
    "en": "английском языке (en)",
    "zh-CN": "упрощённом китайском языке (zh-CN)",
}


_CJK_RE = re.compile(r"[\u4e00-\u9fff]")
# Составные фразы, в которых отдельные слова не должны ложно срабатывать на другую категорию
_COMPOUND_EXCLUSIONS: dict[str, tuple[str, ...]] = {
    "iron": ("cast iron", "cast-iron"),
    "vacuum": ("vacuum insulated", "double-wall vacuum", "vacuum-insulated"),
    "desk": ("desktop",),
    "laptop": ("laptop briefcase", "laptop bag", "laptop sleeve", "for laptop"),
    "charger": ("+ charger", "with charger", "batteries + charger"),
}


def _keyword_matches(word: str, text: str) -> bool:
    """Проверяет совпадение ключевого слова с учётом границ слов (для CJK — подстрока) и составных исключений."""
    needle = word.lower().strip()
    if not needle or not text:
        return False
    cleaned = text
    for phrase in _COMPOUND_EXCLUSIONS.get(needle, ()):
        if phrase in cleaned:
            cleaned = cleaned.replace(phrase, " ")
    if _CJK_RE.search(needle):
        return needle in cleaned
    return re.search(rf"(?<!\w){re.escape(needle)}(?!\w)", cleaned) is not None


def categorize(
    facts: Mapping[str, Any],
    profile: ContentProfileContract,
    *,
    locale: str = "ru",
) -> CategoryAssignment:
    """Категория по внутренней схеме: границы слов, исключения составных фраз и приоритет заголовка."""
    title_text = str(facts.get("title", "")).lower()
    category_text = str(facts.get("category", "")).lower()
    desc_text = str(facts.get("description", "")).lower()
    full_haystack = f"{title_text} {category_text} {desc_text}".strip()

    best: tuple[int, CategoryAssignment] | None = None
    for rule in profile.config.categories:
        matched: list[str] = []
        score = 0
        for word in rule.keywords:
            if _keyword_matches(word, title_text) or _keyword_matches(word, category_text):
                matched.append(word)
                # Многословные фразы и совпадения в заголовке имеют более высокий вес
                score += 4 if " " in word else 3
            elif _keyword_matches(word, desc_text) or _keyword_matches(word, full_haystack):
                matched.append(word)
                score += 2 if " " in word else 1
        if matched and (best is None or score > best[0]):
            best = (
                score,
                CategoryAssignment(
                    code=rule.code,
                    path=rule.path_for_locale(locale),
                    matched=matched,
                    origin=ORIGIN_DETERMINISTIC,
                ),
            )
    if best is not None:
        return best[1]
    fallback = profile.config.fallback_category
    return CategoryAssignment(
        code=fallback.code,
        path=fallback.path_for_locale(locale),
        origin=ORIGIN_DETERMINISTIC,
    )


def _category_query_terms(facts: Mapping[str, Any]) -> list[str]:
    """Собирает поисковые термины для поиска категории товара в открытых источниках."""
    terms: list[str] = []
    for key in ("brand", "model_code", "title"):
        value = facts.get(key)
        if value is not None:
            text = str(value).strip()
            if text and text not in terms:
                terms.append(text)
    if terms:
        terms.append("category")
    return terms


def enrich_category_from_web(
    facts: Mapping[str, Any],
    enrichment_service: SafeEnrichmentService,
    *,
    processing_job_id: UUID | None = None,
    product_id: UUID | None = None,
) -> list[CategorySuggestion]:
    """Ищет категорию товара в открытых источниках по правилам `SafeEnrichmentService`."""
    query_terms = _category_query_terms(facts)
    if not query_terms:
        return []
    try:
        result = enrichment_service.enrich(
            processing_job_id=processing_job_id or uuid4(),
            product_id=product_id or uuid4(),
            query_terms=query_terms,
            target_fields=["category"],
            known_facts={},
            mode=EnrichmentMode.SAFE_ENRICHMENT,
        )
    except (httpx.HTTPError, ValueError, RuntimeError) as exc:
        logger.warning("Ошибка веб-обогащения категории, переход к генерации: %s", exc)
        return []

    suggestions: list[CategorySuggestion] = []
    seen: set[str] = set()
    for candidate in result.candidates:
        raw_path = str(candidate.get("normalized_candidate") or candidate.get("raw_value") or "").strip()
        if not raw_path:
            continue
        key = raw_path.lower()
        if key in seen:
            continue
        seen.add(key)
        suggestions.append(
            CategorySuggestion(
                code=ORIGIN_EXTERNAL_WEB,
                path=raw_path,
                origin=ORIGIN_EXTERNAL_WEB,
                source_url=candidate.get("source_url"),
                source_domain=candidate.get("source_domain"),
            )
        )
    return suggestions


def _normalize_generated_category_payload(raw: Any) -> dict[str, Any]:
    """Нормализует ответ LLM для категории: принимает синонимы ключа пути и игнорирует лишние поля."""
    if not isinstance(raw, Mapping):
        return {}
    path_value: Any = raw.get("path")
    if not path_value:
        for alias in ("category_path", "category", "breadcrumb", "name"):
            candidate = raw.get(alias)
            if isinstance(candidate, str) and candidate.strip():
                path_value = candidate.strip()
                break
    raw_alts = raw.get("alternatives")
    alternatives: list[str] = []
    if isinstance(raw_alts, list):
        for item in raw_alts:
            if isinstance(item, str) and item.strip():
                alternatives.append(item.strip())
            elif isinstance(item, Mapping):
                alt_path = item.get("path") or item.get("category_path") or item.get("category")
                if isinstance(alt_path, str) and alt_path.strip():
                    alternatives.append(alt_path.strip())
    elif isinstance(raw_alts, str) and raw_alts.strip():
        alternatives.append(raw_alts.strip())
    return {
        "path": path_value.strip() if isinstance(path_value, str) and path_value.strip() else None,
        "alternatives": alternatives[:5],
    }


def generate_category_with_llm(
    facts: Mapping[str, Any],
    provider: ModelProvider,
    *,
    locale: str = "ru",
) -> CategoryAssignment | None:
    """Генерирует путь категории маркетплейса через LLM, если правила и веб-поиск не помогли."""
    language_name = _LOCALE_NAMES.get(locale, locale)
    prompt = (
        f"Определи подходящую категорию маркетплейса для товара на {language_name} "
        "в формате иерархического пути через ' / ' (формат: 'Категория / Подкатегория / Тип товара'). "
        "Верни JSON с полями `path` (строка пути) и `alternatives` (список до 3 альтернативных путей). "
        "Категория не обязана входить в заранее заданную схему: подбери наиболее точную категорию по фактам товара."
    )
    try:
        raw = provider.generate_structured(
            prompt=prompt,
            schema_name="GeneratedCategory",
            payload={"facts": dict(facts), "locale": locale},
        )
        parsed = GeneratedCategory.model_validate(_normalize_generated_category_payload(raw))
    except (ValidationError, httpx.HTTPError, ValueError, RuntimeError) as exc:
        logger.warning("Ошибка LLM-генерации категории, возврат к fallback: %s", exc)
        return None

    primary_path = (parsed.path or "").strip()
    if not primary_path:
        return None
    suggestions: list[CategorySuggestion] = [
        CategorySuggestion(code=ORIGIN_GENERATED, path=primary_path, origin=ORIGIN_GENERATED)
    ]
    seen = {primary_path.lower()}
    for alt in parsed.alternatives:
        alt_text = alt.strip()
        if alt_text and alt_text.lower() not in seen:
            seen.add(alt_text.lower())
            suggestions.append(CategorySuggestion(code=ORIGIN_GENERATED, path=alt_text, origin=ORIGIN_GENERATED))
    return CategoryAssignment(
        code=ORIGIN_GENERATED,
        path=primary_path,
        origin=ORIGIN_GENERATED,
        suggestions=suggestions,
    )


def resolve_category(
    facts: Mapping[str, Any],
    profile: ContentProfileContract,
    *,
    locale: str = "ru",
    enrichment_service: SafeEnrichmentService | None = None,
    provider: ModelProvider | None = None,
    processing_job_id: UUID | None = None,
    product_id: UUID | None = None,
) -> CategoryAssignment:
    """Каскад определения категории: детерминированные правила → открытые источники → LLM → документ/fallback."""
    deterministic = categorize(facts, profile, locale=locale)
    fallback_code = profile.config.fallback_category.code
    if deterministic.code != fallback_code:
        return deterministic

    if enrichment_service is not None:
        web_suggestions = enrich_category_from_web(
            facts,
            enrichment_service,
            processing_job_id=processing_job_id,
            product_id=product_id,
        )
        if web_suggestions:
            return CategoryAssignment(
                code=ORIGIN_EXTERNAL_WEB,
                path=web_suggestions[0].path,
                origin=ORIGIN_EXTERNAL_WEB,
                suggestions=web_suggestions,
            )

    if provider is not None:
        generated = generate_category_with_llm(facts, provider, locale=locale)
        if generated is not None:
            return generated

    source_category = str(facts.get("category") or "").strip()
    if source_category:
        return CategoryAssignment(
            code=DEFAULT_FACT_ORIGIN,
            path=source_category,
            origin=DEFAULT_FACT_ORIGIN,
        )

    return deterministic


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
