"""Сборка строк локалей карточки."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from app.agents.card_content import DeterministicCardGenerator
from app.agents.card_content.constants import ORIGIN_GENERATED, ORIGIN_USER
from app.providers.fx import SnapshotExchangeRates
from app.services.content_profile import ContentProfileContract, default_content_profile
from app.services.localization._logging import logger
from app.services.localization.constants import _HAS_LETTER_RE, _NON_TRANSLATABLE_ATTRIBUTE_KEYS, ORIGINAL_LABELS
from app.services.localization.currency import price_display
from app.services.localization.language import detect_language
from app.services.localization.translation import _translate_batch_safely
from app.services.localization.translator import TextTranslator


@dataclass(frozen=True, slots=True)
class _LocaleContext:
    """Общие для всех локалей данные карточки, вычисленные один раз."""

    payload: Mapping[str, Any]
    profile: ContentProfileContract
    translator: TextTranslator | None
    snapshot: SnapshotExchangeRates | None
    facts: Mapping[str, Any]
    fields: Mapping[str, Any]
    origins: Mapping[str, Any]
    gen_locale: Any
    regenerated_fields: set[str] | None
    fallback_fields: set[str]
    original_title: str | None
    original_description: str | None
    source_title: str | None
    source_description: str | None
    language: str
    title_language: str
    description_language: str
    bullets_origin: Any
    raw_attributes: Any
    generated_bullets: list[str]


def _non_empty_strings(values: Any) -> list[str]:
    """Список непустых строк из произвольной последовательности."""
    return [str(item) for item in (values or []) if str(item).strip()]


def _is_description_duplicate(title: str | None, description: str | None) -> bool:
    """Описание пустое или дословно повторяет заголовок (артефакт fallback/кривого факта)."""
    title_text = (title or "").strip().casefold()
    description_text = (description or "").strip().casefold()
    return not description_text or (bool(title_text) and description_text == title_text)


def _meaningful_generated_description(
    context_fields: Mapping[str, Any],
    original_title: str | None,
) -> str | None:
    """Сгенерированное описание, если оно осмысленное (не пустое и не дубль заголовка)."""
    generated = context_fields.get("description")
    if isinstance(generated, str) and generated.strip() and not _is_description_duplicate(original_title, generated):
        return generated
    return None


def _build_context(
    payload: Mapping[str, Any],
    *,
    source_language: str | None,
    profile: ContentProfileContract,
    translator: TextTranslator | None,
    snapshot: SnapshotExchangeRates | None,
) -> _LocaleContext:
    """Извлекает общие поля payload один раз на весь цикл локалей."""
    facts: Mapping[str, Any] = payload.get("facts") or {}
    fields: Mapping[str, Any] = payload.get("fields") or {}
    generation: Mapping[str, Any] = payload.get("generation") or {}
    origins: Mapping[str, Any] = payload.get("field_origins") or {}
    raw_regenerated = generation.get("regenerated_fields")

    original_title = str(facts["title"]) if facts.get("title") else (fields.get("title") or None)
    original_description = (
        str(facts["description"]) if facts.get("description") else (fields.get("description") or None)
    )
    source_title = (
        str(fields["title"]) if origins.get("title") == ORIGIN_USER and fields.get("title") else original_title
    )
    source_description = (
        str(fields["description"])
        if origins.get("description") == ORIGIN_USER and fields.get("description")
        else original_description
    )
    if _is_description_duplicate(original_title, source_description):
        # Факт описания дублирует заголовок (мусорный fallback) — источником для перевода
        # берём осмысленное сгенерированное описание, иначе поле в локалях останется пустым.
        source_description = _meaningful_generated_description(fields, original_title) or source_description
    language = (
        source_language
        or str(facts.get("language") or "")
        or detect_language(f"{original_title or ''} {original_description or ''}")
    )
    return _LocaleContext(
        payload=payload,
        profile=profile,
        translator=translator,
        snapshot=snapshot,
        facts=facts,
        fields=fields,
        origins=origins,
        gen_locale=generation.get("locale"),
        regenerated_fields=set(raw_regenerated) if raw_regenerated is not None else None,
        fallback_fields=set(generation.get("fallback_fields") or []),
        original_title=original_title,
        original_description=original_description,
        source_title=source_title,
        source_description=source_description,
        language=language,
        title_language=detect_language(source_title) if source_title else language,
        description_language=detect_language(source_description) if source_description else language,
        bullets_origin=origins.get("bullets"),
        raw_attributes=fields.get("attributes"),
        generated_bullets=_non_empty_strings(fields.get("bullets")),
    )


def _generated_value(
    ctx: _LocaleContext,
    field_name: str,
    original: str | None,
    *,
    target_locale: str,
    require_lang_match: bool,
) -> str | None:
    """Значение поля, сгенерированное под целевую локаль, если оно пригодно."""
    gen_val = ctx.fields.get(field_name)
    if (
        target_locale == ctx.gen_locale
        and (ctx.regenerated_fields is None or field_name in ctx.regenerated_fields)
        and field_name not in ctx.fallback_fields
        and isinstance(gen_val, str)
        and gen_val
        and gen_val != original
        and (not require_lang_match or detect_language(gen_val) == target_locale)
        # В исходной локали с тем же языком дословный факт перекрывает только
        # текст модели (`GENERATED`): шаблонная сборка без LLM
        # (`DETERMINISTIC`/`SOURCE_DOCUMENT`) не должна подменять оригинал.
        and (
            not require_lang_match
            or (original is not None and detect_language(original) != target_locale)
            or ctx.origins.get(field_name) == ORIGIN_GENERATED
        )
    ):
        return gen_val
    return None


def _category_paths(ctx: _LocaleContext, locale: str) -> tuple[str | None, str | None]:
    """(путь из правил профиля, сырой путь из payload) для целевой локали."""
    category = ctx.payload.get("category")
    if not isinstance(category, Mapping):
        return None, None
    code = str(category.get("code") or "").strip()
    path = str(category.get("path") or "").strip()
    rule_path: str | None = None
    for rule in ctx.profile.config.categories:
        if rule.code == code:
            rule_path = rule.path_for_locale(locale)
            break
    if rule_path is None and code == ctx.profile.config.fallback_category.code:
        rule_path = ctx.profile.config.fallback_category.path_for_locale(locale)
    raw_path = path if rule_path is None and path else None
    return rule_path, raw_path


def _needs_field_translation(
    ctx: _LocaleContext,
    *,
    locale: str,
    is_original: bool,
    source_text: str | None,
    source_lang: str,
    gen_value: str | None,
) -> bool:
    """Нужно ли переводить source_text на locale с учётом сгенерированного значения."""
    if not source_text or gen_value is not None:
        return False
    return source_lang != locale if is_original else True


def _add_bullet_and_attribute_translations(
    ctx: _LocaleContext,
    batch: dict[str, tuple[str, str]],
    *,
    locale: str,
) -> None:
    """Добавляет в batch переводы bullets и атрибутов, если язык отличается от целевого."""
    if (
        ctx.bullets_origin == ORIGIN_GENERATED
        and ctx.generated_bullets
        and "bullets" not in ctx.fallback_fields
        and locale != ctx.gen_locale
        and ctx.translator is not None
    ):
        for idx, item in enumerate(ctx.generated_bullets):
            item_lang = detect_language(item)
            if item_lang != locale:
                batch[f"bullet:{idx}"] = (item, item_lang)
    if ctx.translator is not None and isinstance(ctx.raw_attributes, Mapping):
        for key, raw_value in ctx.raw_attributes.items():
            if raw_value is None:
                continue
            value = str(raw_value).strip()
            if not value or key in _NON_TRANSLATABLE_ATTRIBUTE_KEYS or not _HAS_LETTER_RE.search(value):
                continue
            attr_lang = detect_language(value)
            if attr_lang != locale:
                batch[f"attr:{key}"] = (value, attr_lang)


def _category_suggestion_entries(payload: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    """Список вариантов категории из `payload.category.suggestions` (только словари)."""
    category = payload.get("category")
    if not isinstance(category, Mapping):
        return []
    raw = category.get("suggestions")
    if not isinstance(raw, (list, tuple)):
        return []
    return [item for item in raw if isinstance(item, Mapping)]


def _add_category_suggestion_translations(
    payload: Mapping[str, Any],
    batch: dict[str, tuple[str, str]],
    *,
    locale: str,
    fallback_language: str,
) -> None:
    """Добавляет в batch пути вариантов категории, язык которых отличается от целевого."""
    for idx, item in enumerate(_category_suggestion_entries(payload)):
        path = str(item.get("path") or "").strip()
        if not path:
            continue
        path_lang = detect_language(path) or fallback_language
        if path_lang != locale:
            batch[f"category_suggestion:{idx}"] = (path, path_lang)


def _collect_translation_batch(
    ctx: _LocaleContext,
    *,
    locale: str,
    is_original: bool,
    gen_title: str | None,
    gen_desc: str | None,
    raw_category_path: str | None,
) -> dict[str, tuple[str, str]]:
    """Собирает все поля, которым нужен перевод на `locale`, для одного батч-запроса."""
    batch: dict[str, tuple[str, str]] = {}
    if ctx.source_title and _needs_field_translation(
        ctx,
        locale=locale,
        is_original=is_original,
        source_text=ctx.source_title,
        source_lang=ctx.title_language,
        gen_value=gen_title,
    ):
        batch["title"] = (ctx.source_title, ctx.title_language)
    if ctx.source_description and _needs_field_translation(
        ctx,
        locale=locale,
        is_original=is_original,
        source_text=ctx.source_description,
        source_lang=ctx.description_language,
        gen_value=gen_desc,
    ):
        batch["description"] = (ctx.source_description, ctx.description_language)
    _add_bullet_and_attribute_translations(ctx, batch, locale=locale)
    if raw_category_path:
        cat_lang = detect_language(raw_category_path)
        if cat_lang != locale:
            batch["category_path"] = (raw_category_path, cat_lang)
    _add_category_suggestion_translations(ctx.payload, batch, locale=locale, fallback_language=ctx.language)
    return batch


def _resolve_title_description(
    ctx: _LocaleContext,
    *,
    locale: str,
    is_original: bool,
    gen_title: str | None,
    gen_desc: str | None,
    translated_batch: Mapping[str, str],
    template: Mapping[str, Any],
    extra: dict[str, Any],
) -> tuple[str | None, str | None]:
    """Итоговые title/description локали и статус перевода в `extra`."""
    if not is_original:
        title_tr = gen_title if gen_title is not None else translated_batch.get("title")
        desc_tr = gen_desc if gen_desc is not None else translated_batch.get("description")
        title_ok = bool(title_tr)
        desc_ok = bool(desc_tr)
        title = title_tr if title_ok else template.get("title") or ctx.original_title
        description = desc_tr if desc_ok else template.get("description") or ctx.original_description
        extra["translation_status"] = "TRANSLATED" if (title_ok or desc_ok) else "TEMPLATE"
        return title, description

    title, description = ctx.original_title, ctx.original_description
    description_duplicate = _is_description_duplicate(title, description)
    extra["translation_status"] = "ORIGINAL"
    if gen_title is not None:
        # Сгенерированное значение уже проверено `_generated_value`: оно пригодно для
        # этой локали и отличается от исходного факта — показываем его вместо оригинала.
        title = gen_title
        extra["translation_status"] = "TRANSLATED"
    elif ctx.original_title and ctx.title_language != locale:
        title_tr = translated_batch.get("title")
        if title_tr and detect_language(title_tr) == locale:
            title = title_tr
            extra["translation_status"] = "TRANSLATED"
        else:
            extra["translation_issues"] = ["title"]
            logger.warning(
                "Название карточки не переведено (%s -> %s): %s",
                ctx.title_language,
                locale,
                ctx.original_title,
            )
    if gen_desc is not None:
        description = gen_desc
        extra["translation_status"] = "TRANSLATED"
    elif description_duplicate:
        # Факт описания в исходной локали повторяет заголовок: показываем переведённый/
        # сгенерированный осмысленный текст, чтобы поле не выглядело пустым.
        desc_tr = translated_batch.get("description")
        if desc_tr:
            description = desc_tr
            extra["translation_status"] = "TRANSLATED"
        else:
            description = _meaningful_generated_description(ctx.fields, ctx.original_title) or description
    elif ctx.original_description and ctx.description_language != locale:
        desc_tr = translated_batch.get("description")
        if desc_tr and detect_language(desc_tr) == locale:
            description = desc_tr
            extra["translation_status"] = "TRANSLATED"
    return title, description


def _localized_category_suggestion_paths(
    payload: Mapping[str, Any], translated_batch: Mapping[str, str]
) -> dict[str, str]:
    """Переведённые пути вариантов категории в формате `{индекс: путь}`."""
    localized: dict[str, str] = {}
    for idx, _item in enumerate(_category_suggestion_entries(payload)):
        translated = translated_batch.get(f"category_suggestion:{idx}")
        if isinstance(translated, str) and translated.strip():
            localized[str(idx)] = translated.strip()
    return localized


def _localized_attributes(ctx: _LocaleContext, translated_batch: Mapping[str, str]) -> dict[str, str]:
    """Локализованные атрибуты карточки (только если включён переводчик)."""
    localized: dict[str, str] = {}
    if ctx.translator is None or not isinstance(ctx.raw_attributes, Mapping):
        return localized
    for key, raw_value in ctx.raw_attributes.items():
        if raw_value is None:
            continue
        value = str(raw_value).strip()
        if not value:
            continue
        localized[key] = translated_batch.get(f"attr:{key}", value)
    return localized


def _resolve_bullets(
    ctx: _LocaleContext,
    *,
    locale: str,
    is_original: bool,
    translated_batch: Mapping[str, str],
    template_bullets: list[str],
    localized_attrs: dict[str, str],
    generator: DeterministicCardGenerator,
) -> list[str]:
    """Итоговые bullet-пункты локали."""
    if ctx.bullets_origin == ORIGIN_GENERATED and ctx.generated_bullets and "bullets" not in ctx.fallback_fields:
        if locale == ctx.gen_locale:
            return list(ctx.generated_bullets)
        if ctx.translator is not None:
            return [translated_batch.get(f"bullet:{idx}", item) for idx, item in enumerate(ctx.generated_bullets)]
        return list(ctx.generated_bullets) if is_original else list(template_bullets)
    if ctx.translator is None:
        return list(ctx.generated_bullets) if is_original else list(template_bullets)
    if localized_attrs:
        localized_facts = {**dict(ctx.facts), **localized_attrs}
        localized_template = generator.generate(
            facts=localized_facts, fields=["bullets"], profile=ctx.profile, locale=locale
        )
        return [str(item) for item in (localized_template.get("bullets") or []) if str(item).strip()]
    return list(template_bullets)


def _build_locale_row(
    ctx: _LocaleContext,
    generator: DeterministicCardGenerator,
    *,
    locale: str,
) -> dict[str, Any]:
    """Строка локали для одного кода `locale`."""
    is_original = locale == ctx.language
    extra: dict[str, Any] = {
        "origin_label": ORIGINAL_LABELS.get(locale, ORIGINAL_LABELS["ru"]),
        "original_marker": ORIGINAL_LABELS["ru"] if is_original else None,
    }
    template = generator.generate(
        facts=dict(ctx.facts), fields=["title", "description", "bullets"], profile=ctx.profile, locale=locale
    )
    template_bullets = _non_empty_strings(template.get("bullets"))

    gen_title = _generated_value(ctx, "title", ctx.original_title, target_locale=locale, require_lang_match=is_original)
    gen_desc = _generated_value(
        ctx, "description", ctx.original_description, target_locale=locale, require_lang_match=is_original
    )
    rule_category_path, raw_category_path = _category_paths(ctx, locale)
    batch = _collect_translation_batch(
        ctx,
        locale=locale,
        is_original=is_original,
        gen_title=gen_title,
        gen_desc=gen_desc,
        raw_category_path=raw_category_path,
    )
    translated_batch = _translate_batch_safely(ctx.translator, batch, locale)

    title, description = _resolve_title_description(
        ctx,
        locale=locale,
        is_original=is_original,
        gen_title=gen_title,
        gen_desc=gen_desc,
        translated_batch=translated_batch,
        template=template,
        extra=extra,
    )
    localized_attrs = _localized_attributes(ctx, translated_batch)
    if localized_attrs:
        extra["attributes"] = localized_attrs
    extra["bullets"] = _resolve_bullets(
        ctx,
        locale=locale,
        is_original=is_original,
        translated_batch=translated_batch,
        template_bullets=template_bullets,
        localized_attrs=localized_attrs,
        generator=generator,
    )
    extra["price_display"] = price_display(ctx.payload.get("price"), locale, ctx.snapshot)
    category_path = (
        rule_category_path
        if rule_category_path is not None
        else translated_batch.get("category_path", raw_category_path)
    )
    if category_path:
        extra["category_path"] = category_path
    localized_suggestions = _localized_category_suggestion_paths(ctx.payload, translated_batch)
    if localized_suggestions:
        extra["category_suggestions"] = localized_suggestions
    return {
        "locale": locale,
        "title": title,
        "description": description,
        "original_title": ctx.original_title,
        "original_description": ctx.original_description,
        "original_language": ctx.language,
        "is_original": is_original,
        "fields": extra,
    }


def build_locales(
    payload: Mapping[str, Any],
    *,
    source_language: str | None = None,
    profile: ContentProfileContract | None = None,
    translator: TextTranslator | None = None,
    snapshot: SnapshotExchangeRates | None = None,
    target_locales: Sequence[str] | None = None,
) -> list[dict[str, Any]]:
    """Строит строки локалей карточки; оригинал источника сохраняется дословно в каждой локали."""
    active_profile = profile or default_content_profile()
    ctx = _build_context(
        payload,
        source_language=source_language,
        profile=active_profile,
        translator=translator,
        snapshot=snapshot,
    )
    generator = DeterministicCardGenerator()
    locales_to_build = list(target_locales) if target_locales is not None else list(active_profile.config.locales)
    return [_build_locale_row(ctx, generator, locale=locale) for locale in locales_to_build]
