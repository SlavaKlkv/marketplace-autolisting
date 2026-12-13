"""Локализация карточек ru/en/zh-CN: дословный оригинал, метка «Оригинал» и отображение цены по снимку курса."""

from __future__ import annotations

from collections.abc import Mapping
from decimal import Decimal
import logging
import re
from typing import Any, Protocol

from app.agents.card_content import DeterministicCardGenerator, extract_numbers
from app.agents.card_content.constants import ORIGIN_GENERATED
from app.agents.card_content.generators import LOCALE_LANGUAGE_NAMES
from app.providers.contracts import ModelProvider
from app.providers.fx import ExchangeRateError, SnapshotExchangeRates
from app.schemas.enums import SupportedLocale
from app.services.content_profile import ContentProfileContract, default_content_profile

logger = logging.getLogger(__name__)

# Метка оригинала на каждом языке интерфейса (основная — «Оригинал»)
ORIGINAL_LABELS: dict[str, str] = {"ru": "Оригинал", "en": "Original", "zh-CN": "原文"}


def _locale_currencies() -> dict[str, str]:
    """Валюты отображения по локали из справочника configs/currencies."""
    from app.services.currency_catalog import get_currency_catalog

    catalog = get_currency_catalog()
    result: dict[str, str] = {}
    for locale in ("ru", "en", "zh-CN"):
        currency = catalog.locale_currency(locale)
        if currency is not None:
            result[locale] = currency
    return result


# Совместимость: зеркало locale_defaults справочника (обновляется через _locale_currencies в рантайме)
LOCALE_CURRENCIES: dict[str, str] = {"ru": "RUB", "en": "USD", "zh-CN": "CNY"}

_CJK_RE = re.compile(r"[\u4e00-\u9fff]")
_CYRILLIC_RE = re.compile(r"[\u0400-\u04ff]")
_HAS_LETTER_RE = re.compile(r"[A-Za-z\u0400-\u04ff\u4e00-\u9fff]")
_NON_TRANSLATABLE_ATTRIBUTE_KEYS: frozenset[str] = frozenset(
    {"brand", "sku", "model_code", "gtin", "source_product_code"}
)


class TextTranslator(Protocol):
    """Переводчик текста; результат проходит проверку сохранения чисел."""

    def translate(self, *, text: str, source_language: str, target_language: str) -> str:
        """Переводит текст на целевой язык."""
        ...


class ProviderTextTranslator:
    """Переводчик поверх `ModelProvider` (структурированный ответ `{"text": ...}`)."""

    def __init__(self, provider: ModelProvider) -> None:
        self._provider = provider

    def translate(self, *, text: str, source_language: str, target_language: str) -> str:
        target_name = LOCALE_LANGUAGE_NAMES.get(target_language, target_language)
        raw = self._provider.generate_structured(
            prompt=(
                f"Переведи текст с {source_language} на {target_name} точно, "
                "не добавляя и не меняя числа и характеристики. "
                "Названия брендов, моделей/артикулов, кодов и устоявшиеся термины, которые должны "
                "оставаться на английском или языке оригинала, не переводи. "
                'Верни JSON-объект вида {"text": "<перевод>"}.'
            ),
            schema_name="TranslationResult",
            payload={"text": text, "source_language": source_language, "target_language": target_language},
        )
        translated = raw.get("text")
        if not isinstance(translated, str):
            raise ValueError("Некорректный ответ переводчика")
        return translated


def detect_language(text: str) -> str:
    """Грубое определение языка источника: CJK → zh-CN, кириллица → ru, иначе en."""
    if _CJK_RE.search(text):
        return SupportedLocale.ZH_CN.value
    if _CYRILLIC_RE.search(text):
        return SupportedLocale.RU.value
    return SupportedLocale.EN.value


def required_fx_pairs(price_currency: str | None, locales: list[str] | None = None) -> list[tuple[str, str]]:
    """Пары валют, которые должен покрывать снимок курса для локалей карточки."""
    if not price_currency:
        return []
    locale_map = _locale_currencies()
    targets = {locale_map[loc] for loc in (locales or list(locale_map)) if loc in locale_map}
    return sorted((price_currency, target) for target in targets if target != price_currency)


def price_display(
    price: Mapping[str, Any] | None, locale: str, snapshot: SnapshotExchangeRates | None
) -> dict[str, Any] | None:
    """Исходная цена и пересчёт в валюту локали по курсу снимка задачи (Decimal, без float)."""
    if not price:
        return None
    display: dict[str, Any] = {"original": {"amount": price["amount"], "currency": price["currency"]}}
    target = _locale_currencies().get(locale)
    if snapshot is None or target is None or target == price["currency"]:
        display["converted"] = None
        return display
    try:
        converted = snapshot.convert(Decimal(price["amount"]), price["currency"], target)
        rate = snapshot.rate(price["currency"], target)
    except ExchangeRateError:
        display["converted"] = None
        return display
    display["converted"] = {
        "amount": format(converted, "f"),
        "currency": target,
        "rate": format(rate, "f"),
        "snapshot_fingerprint": snapshot.fingerprint,
    }
    return display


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


def build_locales(
    payload: Mapping[str, Any],
    *,
    source_language: str | None = None,
    profile: ContentProfileContract | None = None,
    translator: TextTranslator | None = None,
    snapshot: SnapshotExchangeRates | None = None,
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
    original_title = str(facts["title"]) if facts.get("title") else (fields.get("title") or None)
    original_description = (
        str(facts["description"]) if facts.get("description") else (fields.get("description") or None)
    )
    language = (
        source_language
        or str(facts.get("language") or "")
        or detect_language(f"{original_title or ''} {original_description or ''}")
    )
    title_language = detect_language(original_title) if original_title else language
    description_language = detect_language(original_description) if original_description else language
    generator = DeterministicCardGenerator()
    locales: list[dict[str, Any]] = []
    for locale in active_profile.config.locales:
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
        if is_original:
            title, description = original_title, original_description
            extra["translation_status"] = "ORIGINAL"
            if original_title and title_language != locale:
                generated_title = fields.get("title")
                use_generated_title = (
                    locale == gen_locale
                    and (regenerated_fields is None or "title" in regenerated_fields)
                    and "title" not in fallback_fields
                    and isinstance(generated_title, str)
                    and generated_title != original_title
                    and detect_language(generated_title) == locale
                )
                title_tr, title_ok = (
                    (generated_title, True)
                    if use_generated_title
                    else _translate_safely(translator, original_title, title_language, locale)
                )
                if title_ok and title_tr and detect_language(title_tr) == locale:
                    title = title_tr
                    extra["translation_status"] = "TRANSLATED"
                else:
                    extra["translation_issues"] = ["title"]
                    logger.warning(
                        "Название карточки не переведено (%s -> %s): %s", title_language, locale, original_title
                    )
            if original_description and description_language != locale:
                generated_desc = fields.get("description")
                use_generated_desc = (
                    locale == gen_locale
                    and (regenerated_fields is None or "description" in regenerated_fields)
                    and "description" not in fallback_fields
                    and isinstance(generated_desc, str)
                    and generated_desc != original_description
                    and detect_language(generated_desc) == locale
                )
                desc_tr, desc_ok = (
                    (generated_desc, True)
                    if use_generated_desc
                    else _translate_safely(translator, original_description, description_language, locale)
                )
                if desc_ok and desc_tr and detect_language(desc_tr) == locale:
                    description = desc_tr
                    extra["translation_status"] = "TRANSLATED"
        else:
            title_tr, title_ok = _resolve_locale_text(
                field_name="title",
                locale=locale,
                gen_locale=gen_locale,
                regenerated_fields=regenerated_fields,
                fallback_fields=fallback_fields,
                generated_value=fields.get("title"),
                original_value=original_title,
                translator=translator,
                source_language=title_language,
            )
            desc_tr, desc_ok = _resolve_locale_text(
                field_name="description",
                locale=locale,
                gen_locale=gen_locale,
                regenerated_fields=regenerated_fields,
                fallback_fields=fallback_fields,
                generated_value=fields.get("description"),
                original_value=original_description,
                translator=translator,
                source_language=description_language,
            )

            title = title_tr if title_ok else template.get("title") or original_title
            description = desc_tr if desc_ok else template.get("description") or original_description
            extra["translation_status"] = "TRANSLATED" if (title_ok or desc_ok) else "TEMPLATE"
        localized_attrs = _localize_attributes(
            attributes=fields.get("attributes"),
            locale=locale,
            translator=translator,
        )
        if localized_attrs:
            extra["attributes"] = localized_attrs
        effective_bullets = template_bullets
        if localized_attrs:
            localized_facts = {**dict(facts), **localized_attrs}
            localized_template = generator.generate(
                facts=localized_facts, fields=["bullets"], profile=active_profile, locale=locale
            )
            effective_bullets = [str(item) for item in (localized_template.get("bullets") or []) if str(item).strip()]
        extra["bullets"] = _localize_bullets(
            locale=locale,
            gen_locale=gen_locale,
            is_original=is_original,
            fallback_fields=fallback_fields,
            bullets_origin=(payload.get("field_origins") or {}).get("bullets"),
            generated_bullets=generated_bullets,
            template_bullets=effective_bullets,
            translator=translator,
        )
        extra["price_display"] = price_display(payload.get("price"), locale, snapshot)
        category_path = _resolve_locale_category_path(
            category=payload.get("category"),
            locale=locale,
            gen_locale=gen_locale,
            profile=active_profile,
            translator=translator,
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
