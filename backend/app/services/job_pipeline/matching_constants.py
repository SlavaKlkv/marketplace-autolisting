"""Пороги и константы кросс-документного сопоставления товаров."""

from __future__ import annotations

from decimal import Decimal
import re

AUTO_MERGE_THRESHOLD = Decimal("0.85")
# Фото ↔ каталог / фото ↔ фото (ракурсы): LLM часто 0.80–0.84 — достаточно для автослияния.
PHOTO_CATALOG_AUTO_MERGE_THRESHOLD = Decimal("0.80")
PHOTO_AUTO_MERGE_THRESHOLD = PHOTO_CATALOG_AUTO_MERGE_THRESHOLD
CONFLICT_THRESHOLD = Decimal("0.55")
MEDIA_ROLE_PRIORITY: dict[str, int] = {
    "hero": 5,
    "main": 5,
    "front": 4,
    "angle": 3,
    "product": 3,
    "detail": 2,
    "kit_part": 2,
    "dimension_scheme": 1,
    "scheme": 1,
    "packaging": 1,
    "label": 0,
    "barcode": 0,
    "noise": -1,
}
TOKEN_RE = re.compile(r"[a-zа-яё0-9]{2,}", re.IGNORECASE)
