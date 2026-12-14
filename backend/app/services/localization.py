"""Локализация карточек ru/en/zh-CN: дословный оригинал, метка «Оригинал» и отображение цены по снимку курса."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from decimal import Decimal
import logging
import re
from typing import Any, Protocol

from app.agents.card_content import DeterministicCardGenerator, extract_numbers
from app.agents.card_content.constants import ORIGIN_GENERATED, ORIGIN_USER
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

    def translate_batch(self, *, items: Mapping[str, str], target_language: str) -> dict[str, str]:
        """Переводит словарь текстовых полей на целевой язык за один запрос к модели."""
        if not items:
            return {}
        target_name = LOCALE_LANGUAGE_NAMES.get(target_language, target_language)
        raw = self._provider.generate_structured(
            prompt=(
                f"Переведи все значения словаря items на {target_name} точно, "
                "не добавляя и не меняя ключи, числа и характеристики. "
                "Названия брендов, моделей/артикулов, кодов и устоявшиеся термины, которые должны "
                "оставаться на английском или языке оригинала, не переводи. "
                'Верни JSON-объект вида {"items": {"<key>": "<перевод>", ...}}.'
            ),
            schema_name="BatchTranslationResult",
            payload={"items": dict(items), "target_language": target_language},
        )
        translated_items = raw.get("items")
        if not isinstance(translated_items, Mapping):
            raise ValueError("Некорректный ответ пакетного переводчика")
        return {str(k): str(v) for k, v in translated_items.items() if isinstance(v, str)}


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
        try:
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
        for key, (orig_text, _) in items.items():
            candidate = raw_translated.get(key)
            if not isinstance(candidate, str):
                continue
            cleaned = candidate.strip()
            if cleaned and extract_numbers(cleaned) == extract_numbers(orig_text):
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
            if source_title and (translator is None or gen_title is None):
                batch_request["title"] = (source_title, title_language)
            if source_description and (translator is None or gen_desc is None):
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
            title_tr = (
                gen_title if (translator is not None and gen_title is not None) else translated_batch.get("title")
            )
            desc_tr = (
                gen_desc if (translator is not None and gen_desc is not None) else translated_batch.get("description")
            )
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
