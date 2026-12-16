"""Сборка строк локалей карточки."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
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
    facts: Mapping[str, Any] = payload.get("facts") or {}
    fields: Mapping[str, Any] = payload.get("fields") or {}
    generation: Mapping[str, Any] = payload.get("generation") or {}
    gen_locale = generation.get("locale")
    raw_regenerated = generation.get("regenerated_fields")
    regenerated_fields = set(raw_regenerated) if raw_regenerated is not None else None
    fallback_fields = set(generation.get("fallback_fields") or [])
    origins: Mapping[str, Any] = payload.get("field_origins") or {}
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
    language = (
        source_language
        or str(facts.get("language") or "")
        or detect_language(f"{original_title or ''} {original_description or ''}")
    )
    title_language = detect_language(source_title) if source_title else language
    description_language = detect_language(source_description) if source_description else language
    generator = DeterministicCardGenerator()
    locales_to_build = list(target_locales) if target_locales is not None else list(active_profile.config.locales)
    bullets_origin = (payload.get("field_origins") or {}).get("bullets")
    raw_attributes = fields.get("attributes")
    locales: list[dict[str, Any]] = []
    for locale in locales_to_build:
        is_original = locale == language
        extra: dict[str, Any] = {
            "origin_label": ORIGINAL_LABELS.get(locale, ORIGINAL_LABELS["ru"]),
            "original_marker": ORIGINAL_LABELS["ru"] if is_original else None,
        }
        generated_bullets = [str(item) for item in (fields.get("bullets") or []) if str(item).strip()]
        template = generator.generate(
            facts=dict(facts), fields=["title", "description", "bullets"], profile=active_profile, locale=locale
        )
        template_bullets = [str(item) for item in (template.get("bullets") or []) if str(item).strip()]

        # Собираем все поля, которым нужен перевод на `locale`, для одного батч-запроса.
        batch_request: dict[str, tuple[str, str]] = {}

        def _can_use_generated(
            field_name: str,
            orig_val: str | None,
            *,
            target_locale: str,
            require_lang_match: bool,
        ) -> str | None:
            gen_val = fields.get(field_name)
            if (
                target_locale == gen_locale
                and (regenerated_fields is None or field_name in regenerated_fields)
                and field_name not in fallback_fields
                and isinstance(gen_val, str)
                and gen_val
                and gen_val != orig_val
                and (not require_lang_match or detect_language(gen_val) == target_locale)
            ):
                return gen_val
            return None

        gen_title = _can_use_generated("title", original_title, target_locale=locale, require_lang_match=is_original)
        gen_desc = _can_use_generated(
            "description", original_description, target_locale=locale, require_lang_match=is_original
        )

        if is_original:
            if source_title and title_language != locale and gen_title is None:
                batch_request["title"] = (source_title, title_language)
            if source_description and description_language != locale and gen_desc is None:
                batch_request["description"] = (source_description, description_language)
        else:
            if source_title and gen_title is None:
                batch_request["title"] = (source_title, title_language)
            if source_description and gen_desc is None:
                batch_request["description"] = (source_description, description_language)

        if (
            bullets_origin == ORIGIN_GENERATED
            and generated_bullets
            and "bullets" not in fallback_fields
            and locale != gen_locale
            and translator is not None
        ):
            for idx, item in enumerate(generated_bullets):
                item_lang = detect_language(item)
                if item_lang != locale:
                    batch_request[f"bullet:{idx}"] = (item, item_lang)

        if translator is not None and isinstance(raw_attributes, Mapping):
            for key, raw_value in raw_attributes.items():
                if raw_value is None:
                    continue
                value = str(raw_value).strip()
                if not value or key in _NON_TRANSLATABLE_ATTRIBUTE_KEYS or not _HAS_LETTER_RE.search(value):
                    continue
                attr_lang = detect_language(value)
                if attr_lang != locale:
                    batch_request[f"attr:{key}"] = (value, attr_lang)

        category = payload.get("category")
        rule_category_path: str | None = None
        raw_category_path: str | None = None
        if isinstance(category, Mapping):
            code = str(category.get("code") or "").strip()
            path = str(category.get("path") or "").strip()
            for rule in active_profile.config.categories:
                if rule.code == code:
                    rule_category_path = rule.path_for_locale(locale)
                    break
            if rule_category_path is None and code == active_profile.config.fallback_category.code:
                rule_category_path = active_profile.config.fallback_category.path_for_locale(locale)
            if rule_category_path is None and path:
                raw_category_path = path
                cat_lang = detect_language(path)
                if cat_lang != locale:
                    batch_request["category_path"] = (path, cat_lang)

        translated_batch = _translate_batch_safely(translator, batch_request, locale)

        if is_original:
            title, description = original_title, original_description
            extra["translation_status"] = "ORIGINAL"
            if original_title and title_language != locale:
                title_tr = gen_title if gen_title is not None else translated_batch.get("title")
                if title_tr and detect_language(title_tr) == locale:
                    title = title_tr
                    extra["translation_status"] = "TRANSLATED"
                else:
                    extra["translation_issues"] = ["title"]
                    logger.warning(
                        "Название карточки не переведено (%s -> %s): %s", title_language, locale, original_title
                    )
            if original_description and description_language != locale:
                desc_tr = gen_desc if gen_desc is not None else translated_batch.get("description")
                if desc_tr and detect_language(desc_tr) == locale:
                    description = desc_tr
                    extra["translation_status"] = "TRANSLATED"
        else:
            title_tr = gen_title if gen_title is not None else translated_batch.get("title")
            desc_tr = gen_desc if gen_desc is not None else translated_batch.get("description")
            title_ok = bool(title_tr)
            desc_ok = bool(desc_tr)
            title = title_tr if title_ok else template.get("title") or original_title
            description = desc_tr if desc_ok else template.get("description") or original_description
            extra["translation_status"] = "TRANSLATED" if (title_ok or desc_ok) else "TEMPLATE"

        localized_attrs: dict[str, str] = {}
        if translator is not None and isinstance(raw_attributes, Mapping):
            for key, raw_value in raw_attributes.items():
                if raw_value is None:
                    continue
                value = str(raw_value).strip()
                if not value:
                    continue
                localized_attrs[key] = translated_batch.get(f"attr:{key}", value)
        if localized_attrs:
            extra["attributes"] = localized_attrs

        if bullets_origin == ORIGIN_GENERATED and generated_bullets and "bullets" not in fallback_fields:
            if locale == gen_locale:
                extra["bullets"] = list(generated_bullets)
            elif translator is not None:
                extra["bullets"] = [
                    translated_batch.get(f"bullet:{idx}", item) for idx, item in enumerate(generated_bullets)
                ]
            else:
                extra["bullets"] = list(generated_bullets) if is_original else list(template_bullets)
        elif translator is None:
            extra["bullets"] = list(generated_bullets) if is_original else list(template_bullets)
        elif localized_attrs:
            localized_facts = {**dict(facts), **localized_attrs}
            localized_template = generator.generate(
                facts=localized_facts, fields=["bullets"], profile=active_profile, locale=locale
            )
            extra["bullets"] = [str(item) for item in (localized_template.get("bullets") or []) if str(item).strip()]
        else:
            extra["bullets"] = list(template_bullets)

        extra["price_display"] = price_display(payload.get("price"), locale, snapshot)
        category_path = (
            rule_category_path
            if rule_category_path is not None
            else translated_batch.get("category_path", raw_category_path)
        )
        if category_path:
            extra["category_path"] = category_path
        locales.append(
            {
                "locale": locale,
                "title": title,
                "description": description,
                "original_title": original_title,
                "original_description": original_description,
                "original_language": language,
                "is_original": is_original,
                "fields": extra,
            }
        )
    return locales
