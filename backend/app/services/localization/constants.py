"""Константы и шаблоны для локализации карточек."""

from __future__ import annotations

import re

# Метка оригинала на каждом языке интерфейса (основная — «Оригинал»)
ORIGINAL_LABELS: dict[str, str] = {"ru": "Оригинал", "en": "Original", "zh-CN": "原文"}

# Совместимость: зеркало locale_defaults справочника (обновляется через _locale_currencies в рантайме)
LOCALE_CURRENCIES: dict[str, str] = {"ru": "RUB", "en": "USD", "zh-CN": "CNY"}

_CJK_RE = re.compile(r"[\u4e00-\u9fff]")
_CYRILLIC_RE = re.compile(r"[\u0400-\u04ff]")
_HAS_LETTER_RE = re.compile(r"[A-Za-z\u0400-\u04ff\u4e00-\u9fff]")
_NON_TRANSLATABLE_ATTRIBUTE_KEYS: frozenset[str] = frozenset(
    {"brand", "sku", "model_code", "gtin", "source_product_code"}
)
