"""Локализация карточек ru/en/zh-CN: дословный оригинал, метка «Оригинал» и отображение цены по снимку курса."""

from app.services.localization import system_messages
from app.services.localization._logging import logger
from app.services.localization.build_locales import build_locales
from app.services.localization.constants import LOCALE_CURRENCIES, ORIGINAL_LABELS
from app.services.localization.currency import price_display, required_fx_pairs
from app.services.localization.language import detect_language
from app.services.localization.translation import is_translatable_attribute, translate_pending_locale_fields
from app.services.localization.translator import ProviderTextTranslator, TextTranslator

__all__ = [
    "logger",
    "LOCALE_CURRENCIES",
    "ORIGINAL_LABELS",
    "ProviderTextTranslator",
    "TextTranslator",
    "build_locales",
    "detect_language",
    "is_translatable_attribute",
    "system_messages",
    "price_display",
    "required_fx_pairs",
    "translate_pending_locale_fields",
]
