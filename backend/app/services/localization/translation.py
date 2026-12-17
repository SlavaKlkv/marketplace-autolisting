"""Перевод полей и вспомогательные функции локализации текста."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from app.agents.card_content import extract_numbers
from app.agents.card_content.constants import ORIGIN_GENERATED
from app.services.content_profile import ContentProfileContract
from app.services.localization._logging import logger
from app.services.localization.constants import (
    _HAS_LETTER_RE,
    _NON_TRANSLATABLE_ATTRIBUTE_KEYS,
)
from app.services.localization.language import detect_language
from app.services.localization.translator import TextTranslator


def _translate_safely(
    translator: TextTranslator | None, text: str | None, source: str, target: str
) -> tuple[str | None, bool]:
    """Перевод с проверкой сохранения чисел; при сбое возвращает (None, False)."""
    if translator is None or not text:
        return None, False
    try:
        translated = translator.translate(text=text, source_language=source, target_language=target).strip()
    except Exception as exc:
        logger.warning(
            "Ошибка перевода (%s -> %s): %s: %s",
            source,
            target,
            type(exc).__name__,
            exc,
        )
        return None, False
    if not translated or extract_numbers(translated) != extract_numbers(text):
        return None, False
    return translated, True


def _resolve_locale_text(
    *,
    field_name: str,
    locale: str,
    gen_locale: Any,
    regenerated_fields: set[str] | None,
    fallback_fields: set[str],
    generated_value: Any,
    original_value: str | None,
    translator: TextTranslator | None,
    source_language: str,
) -> tuple[str | None, bool]:
    """Использует сгенерированное LLM поле целевой локали или переводит оригинал."""
    if (
        translator is not None
        and locale == gen_locale
        and (regenerated_fields is None or field_name in regenerated_fields)
        and isinstance(generated_value, str)
        and generated_value
        and field_name not in fallback_fields
        and generated_value != original_value
    ):
        return generated_value, True
    return _translate_safely(translator, original_value, source_language, locale)


def _resolve_locale_category_path(
    *,
    category: Mapping[str, Any] | None,
    locale: str,
    gen_locale: Any,
    profile: ContentProfileContract,
    translator: TextTranslator | None,
) -> str | None:
    """Возвращает путь категории на целевом языке локали (из правил профиля или через переводчик)."""
    if not category:
        return None
    code = str(category.get("code") or "").strip()
    path = str(category.get("path") or "").strip()
    for rule in profile.config.categories:
        if rule.code == code:
            return rule.path_for_locale(locale)
    if code == profile.config.fallback_category.code:
        return profile.config.fallback_category.path_for_locale(locale)
    if not path:
        return None
    cat_language = detect_language(path)
    if cat_language == locale:
        return path
    translated, ok = _translate_safely(translator, path, cat_language, locale)
    return translated if ok and translated else path


def _localize_bullets(
    *,
    locale: str,
    gen_locale: Any,
    is_original: bool,
    fallback_fields: set[str],
    bullets_origin: str | None,
    generated_bullets: list[str],
    template_bullets: list[str],
    translator: TextTranslator | None,
) -> list[str]:
    """Возвращает буллиты на целевом языке локали (с переводом при наличии translator)."""
    if bullets_origin == ORIGIN_GENERATED and generated_bullets and "bullets" not in fallback_fields:
        if locale == gen_locale:
            return list(generated_bullets)
        if translator is not None:
            result: list[str] = []
            for item in generated_bullets:
                item_lang = detect_language(item)
                if item_lang == locale:
                    result.append(item)
                    continue
                translated, ok = _translate_safely(translator, item, item_lang, locale)
                result.append(translated if ok and translated else item)
            return result
    if translator is None:
        return list(generated_bullets) if is_original else list(template_bullets)
    return list(template_bullets)


def _localize_attributes(
    *,
    attributes: Mapping[str, Any] | None,
    locale: str,
    translator: TextTranslator | None,
) -> dict[str, str]:
    """Переводит текстовые значения атрибутов карточки на целевой язык, сохраняя бренды и коды."""
    if translator is None or not isinstance(attributes, Mapping):
        return {}
    localized: dict[str, str] = {}
    for key, raw_value in attributes.items():
        if raw_value is None:
            continue
        value = str(raw_value).strip()
        if not value:
            continue
        if key in _NON_TRANSLATABLE_ATTRIBUTE_KEYS or not _HAS_LETTER_RE.search(value):
            localized[key] = value
            continue
        attr_lang = detect_language(value)
        if attr_lang == locale:
            localized[key] = value
            continue
        translated, ok = _translate_safely(translator, value, attr_lang, locale)
        localized[key] = translated if ok and translated else value
    return localized


def _translate_batch_safely(
    translator: TextTranslator | None,
    items: Mapping[str, tuple[str, str]],
    target: str,
) -> dict[str, str]:
    """Пакетный перевод `{key: (text, source_lang)}` с проверкой сохранения чисел по каждому полю."""
    if translator is None or not items:
        return {}
    batch_fn = getattr(translator, "translate_batch", None)
    if callable(batch_fn):
        raw_texts = {key: text for key, (text, _) in items.items()}
        batch_sources = {key: source_lang for key, (_, source_lang) in items.items()}
        try:
            try:
                raw_translated = batch_fn(items=raw_texts, target_language=target, source_languages=batch_sources)
            except TypeError:
                # Старые переводчики без source_languages — используем прежний вызов.
                raw_translated = batch_fn(items=raw_texts, target_language=target)
        except Exception as exc:
            source_lang = next(iter(items.values()))[1]
            logger.warning(
                "Ошибка перевода (%s -> %s): %s: %s",
                source_lang,
                target,
                type(exc).__name__,
                exc,
            )
            return {}
        if not isinstance(raw_translated, Mapping):
            return {}
        verified: dict[str, str] = {}
        for key, (orig_text, source_lang) in items.items():
            candidate = raw_translated.get(key)
            if not isinstance(candidate, str):
                continue
            cleaned = candidate.strip()
            if not cleaned or extract_numbers(cleaned) != extract_numbers(orig_text):
                continue
            if cleaned == orig_text.strip() and source_lang != target and detect_language(cleaned) != target:
                # Модель вернула текст без перевода — не считаем поле переведённым.
                continue
            verified[key] = cleaned
        return verified
    result: dict[str, str] = {}
    for key, (orig_text, source_lang) in items.items():
        translated, ok = _translate_safely(translator, orig_text, source_lang, target)
        if ok and translated:
            result[key] = translated
    return result


def is_translatable_attribute(key: str, value: str) -> bool:
    """Проверяет, требует ли значение атрибута перевода в других локалях."""
    cleaned = value.strip()
    return bool(cleaned) and key not in _NON_TRANSLATABLE_ATTRIBUTE_KEYS and bool(_HAS_LETTER_RE.search(cleaned))


def translate_pending_locale_fields(
    pending: Mapping[str, Any],
    *,
    target_locale: str,
    translator: TextTranslator | None,
) -> dict[str, str]:
    """Инкрементально допереводит только изменённые поля из очереди pending_translations."""
    ready: dict[str, str] = {}
    batch_request: dict[str, tuple[str, str]] = {}
    for key, entry in pending.items():
        if not isinstance(entry, Mapping):
            continue
        text = str(entry.get("text") or "").strip()
        if not text:
            continue
        source_lang = str(entry.get("source_locale") or "").strip() or detect_language(text)
        if source_lang == target_locale:
            ready[key] = text
        else:
            batch_request[key] = (text, source_lang)
    if batch_request and translator is not None:
        translated = _translate_batch_safely(translator, batch_request, target_locale)
        ready.update(translated)
    return ready
