"""Единые правила товарной идентичности: SKU / model / код в начале title.

VLM и текстовые форматы часто кладут артикул в `model_code` или в начало названия
(`620-80 浴室柜`), а `source_product_code` оставляют пустым. Без нормализации
пайплайн плодит «безымянные» товары и ломает reconcile медиа по SKU.
"""

from __future__ import annotations

import re
from typing import Any

# AUD-001, DOCX-001, KIT-002-A, TEST-LANG-01, а также чисто цифровые 620-80 / 615-100
_LEADING_PRODUCT_CODE_RE = re.compile(
    r"^(?P<code>"
    r"[A-Za-z]{1,12}[-_]?\d{1,6}(?:[-_][A-Za-z0-9]{1,12})?"
    r"|"
    r"\d{2,6}[-_]\d{1,6}"
    r")\b",
)


def _blank(value: Any) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def extract_leading_product_code(text: str | None) -> str | None:
    """Достаёт ведущий артикул/модель из свободного текста названия."""
    if not text:
        return None
    match = _LEADING_PRODUCT_CODE_RE.match(str(text).strip())
    return match.group("code") if match else None


def enrich_row_identity(row: dict[str, Any]) -> dict[str, Any]:
    """Дополняет строку: model_code → source_product_code; код из title → оба поля.

    Мутирует и возвращает тот же dict для удобства цепочек.
    """
    code = None if _blank(row.get("source_product_code")) else str(row.get("source_product_code")).strip()
    model = None if _blank(row.get("model_code")) else str(row.get("model_code")).strip()
    title = None if _blank(row.get("title")) else str(row.get("title")).strip()

    if code is None and model:
        code = model
        row["source_product_code"] = model
    if code is None and title:
        leading = extract_leading_product_code(title)
        if leading:
            code = leading
            row["source_product_code"] = leading
            if model is None:
                row["model_code"] = leading
    elif model is None and code:
        row["model_code"] = code
    return row
