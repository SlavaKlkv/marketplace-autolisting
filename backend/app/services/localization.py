"""Локализация карточек ru/en/zh-CN: дословный оригинал, метка «Оригинал» и отображение цены по снимку курса."""

from __future__ import annotations

from collections.abc import Mapping
from decimal import Decimal
import re
from typing import Any, Protocol

from app.agents.card_content import DeterministicCardGenerator, extract_numbers
from app.providers.contracts import ModelProvider
from app.providers.fx import ExchangeRateError, SnapshotExchangeRates
from app.schemas.enums import SupportedLocale
from app.services.content_profile import ContentProfileContract, default_content_profile

# Метка оригинала на каждом языке интерфейса (основная — «Оригинал»)
ORIGINAL_LABELS: dict[str, str] = {"ru": "Оригинал", "en": "Original", "zh-CN": "原文"}
# Валюта отображения цены для локали
LOCALE_CURRENCIES: dict[str, str] = {"ru": "RUB", "en": "USD", "zh-CN": "CNY"}

_CJK_RE = re.compile(r"[\u4e00-\u9fff]")
_CYRILLIC_RE = re.compile(r"[\u0400-\u04ff]")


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
        raw = self._provider.generate_structured(
            prompt="Переведи текст точно, не добавляя и не меняя числа и характеристики.",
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
    targets = {LOCALE_CURRENCIES[loc] for loc in (locales or list(LOCALE_CURRENCIES)) if loc in LOCALE_CURRENCIES}
    return sorted((price_currency, target) for target in targets if target != price_currency)


def price_display(
    price: Mapping[str, Any] | None, locale: str, snapshot: SnapshotExchangeRates | None
) -> dict[str, Any] | None:
    """Исходная цена и пересчёт в валюту локали по курсу снимка задачи (Decimal, без float)."""
    if not price:
        return None
    display: dict[str, Any] = {"original": {"amount": price["amount"], "currency": price["currency"]}}
    target = LOCALE_CURRENCIES.get(locale)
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
    except Exception:
        return None, False
    if not translated or extract_numbers(translated) != extract_numbers(text):
        return None, False
    return translated, True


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
    original_title = str(facts["title"]) if facts.get("title") else (fields.get("title") or None)
    original_description = (
        str(facts["description"]) if facts.get("description") else (fields.get("description") or None)
    )
    language = (
        source_language
        or str(facts.get("language") or "")
        or detect_language(f"{original_title or ''} {original_description or ''}")
    )
    generator = DeterministicCardGenerator()
    locales: list[dict[str, Any]] = []
    for locale in active_profile.config.locales:
        is_original = locale == language
        extra: dict[str, Any] = {
            "origin_label": ORIGINAL_LABELS.get(locale, ORIGINAL_LABELS["ru"]),
            "original_marker": ORIGINAL_LABELS["ru"] if is_original else None,
        }
        if is_original:
            title, description = original_title, original_description
            extra["translation_status"] = "ORIGINAL"
            bullets = list(fields.get("bullets") or [])
        else:
            title_tr, title_ok = _translate_safely(translator, original_title, language, locale)
            desc_tr, desc_ok = _translate_safely(translator, original_description, language, locale)
            template = generator.generate(
                facts=dict(facts), fields=["title", "description", "bullets"], profile=active_profile, locale=locale
            )
            title = title_tr if title_ok else template.get("title") or original_title
            description = desc_tr if desc_ok else template.get("description") or original_description
            bullets = list(template.get("bullets") or [])
            extra["translation_status"] = "TRANSLATED" if (title_ok or desc_ok) else "TEMPLATE"
        extra["bullets"] = bullets
        extra["price_display"] = price_display(payload.get("price"), locale, snapshot)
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
