from __future__ import annotations

import re

GENERATED_TEXT_FIELDS: tuple[str, ...] = ("title", "short_description", "description", "bullets")
ORIGIN_GENERATED = "GENERATED"
ORIGIN_EXTERNAL_WEB = "EXTERNAL_WEB"
ORIGIN_DETERMINISTIC = "DETERMINISTIC"
ORIGIN_USER = "USER_INPUT"
DEFAULT_FACT_ORIGIN = "SOURCE_DOCUMENT"
# Карточки с этой политикой уже хранят происхождение текста по производителю поля.
FIELD_ORIGIN_POLICY = "producer"

# model_code / sku — identity facts, не произвольные attributes карточки
ATTRIBUTE_KEYS: tuple[str, ...] = ("brand", "color", "material", "dimensions", "weight", "warranty")
_BULLET_KEYS: tuple[str, ...] = ("color", "material", "dimensions", "weight", "warranty")

FACT_LABELS: dict[str, dict[str, str]] = {
    "brand": {"ru": "Бренд", "en": "Brand", "zh-CN": "品牌"},
    "model_code": {"ru": "Модель", "en": "Model", "zh-CN": "型号"},
    "color": {"ru": "Цвет", "en": "Color", "zh-CN": "颜色"},
    "material": {"ru": "Материал", "en": "Material", "zh-CN": "材质"},
    "dimensions": {"ru": "Размеры", "en": "Dimensions", "zh-CN": "尺寸"},
    "weight": {"ru": "Вес", "en": "Weight", "zh-CN": "重量"},
    "warranty": {"ru": "Гарантия", "en": "Warranty", "zh-CN": "保修"},
}

UNVERIFIABLE_CLAIMS: dict[str, str | None] = {
    "гарантия": "warranty",
    "warranty": "warranty",
    "保修": "warranty",
    "сертифицирован": "certification",
    "certified": "certification",
    "лучший": None,
    "best": None,
    "№1": None,
    "#1": None,
}

NUMBER_RE = re.compile(r"\d+(?:[.,]\d+)?")
THOUSANDS_RE = re.compile(r"(?<=\d)[ \u00a0](?=\d{3}(?!\d))")

BULLET_KEYS = _BULLET_KEYS
