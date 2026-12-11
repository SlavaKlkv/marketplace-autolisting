"""LLM-извлечение товаров и произвольных характеристик из не-табличных текстовых блоков."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from app.agents.catalog_extraction import _as_dict
from app.logging_config import get_logger
from app.providers.contracts import ModelProvider
from app.providers.text_router import ProviderCycleExhausted

logger = get_logger(__name__)

_TEXT_BLOCK_TYPES: frozenset[str] = frozenset({"paragraph", "document", "slide", "text"})
_CANONICAL_KEYS: tuple[str, ...] = (
    "title",
    "brand",
    "model_code",
    "source_product_code",
    "gtin",
    "price",
    "currency",
    "description",
    "category",
)

_TEXT_EXTRACTION_PROMPT = (
    "Извлеки список товаров и их произвольные характеристики из текста каталога/прайс-листа.\n"
    "Для каждого товара заполни доступные поля: title, brand, model_code, source_product_code, gtin, "
    "price, currency, description, category, а все остальные характеристики (цвет, материал, размеры, "
    "мощность, степень защиты, вес и т.п.) помести в словарь attributes.\n"
    'Верни один JSON-объект вида {"items": [{"title": "...", "brand": "...", "model_code": "...", '
    '"source_product_code": "...", "price": "...", "currency": "...", "description": "...", '
    '"category": "...", "attributes": {"<характеристика>": "<значение>"}}]}.'
)


def collect_text_blocks(blocks: list[Any], *, max_chars: int = 16000) -> str:
    """Собирает текст из не-табличных блоков документа до ограничения `max_chars`."""
    parts: list[str] = []
    total_len = 0
    for raw in blocks:
        block = _as_dict(raw)
        family = block.get("block_family")
        btype = block.get("block_type")
        if family == "table" or (family != "text" and btype not in _TEXT_BLOCK_TYPES):
            continue
        text = str(block.get("raw_content", "")).strip()
        if not text:
            continue
        remaining = max_chars - total_len
        if remaining <= 0:
            break
        if len(text) > remaining:
            parts.append(text[:remaining])
            break
        parts.append(text)
        total_len += len(text) + 1
    return "\n".join(parts)


def _normalize_scalar(value: Any) -> str | None:
    if value is None or isinstance(value, (bool, dict, list)):
        return None
    text = str(value).strip()
    return text or None


def _item_to_row(item: Mapping[str, Any]) -> dict[str, Any] | None:
    row: dict[str, Any] = {}
    for key in _CANONICAL_KEYS:
        normalized = _normalize_scalar(item.get(key))
        if normalized is not None:
            row[key] = normalized

    attrs = item.get("attributes")
    if isinstance(attrs, Mapping):
        for attr_key, attr_val in attrs.items():
            key_str = str(attr_key).strip()
            val_str = _normalize_scalar(attr_val)
            if key_str and val_str is not None and key_str not in row:
                row[key_str] = val_str

    for extra_key, extra_val in item.items():
        key_str = str(extra_key).strip()
        if key_str == "attributes" or key_str in row:
            continue
        val_str = _normalize_scalar(extra_val)
        if key_str and val_str is not None:
            row[key_str] = val_str

    if not (row.get("title") or row.get("model_code") or row.get("source_product_code")):
        return None
    return row


def extract_rows_from_text_blocks(
    blocks: list[Any],
    *,
    provider: ModelProvider | None,
    max_items: int = 50,
) -> list[dict[str, Any]]:
    """Извлекает строки товаров через LLM из текстовых блоков (`TXT`, `DOCX`, `PPTX`)."""
    if provider is None:
        return []
    text = collect_text_blocks(blocks)
    if not text:
        return []

    try:
        raw = provider.generate_structured(
            prompt=_TEXT_EXTRACTION_PROMPT,
            schema_name="ExtractedTextProducts",
            payload={"text": text, "max_items": max_items},
        )
    except ProviderCycleExhausted:
        raise
    except Exception as exc:
        logger.warning(
            "text_product_extraction_failed",
            error=type(exc).__name__,
            detail=str(exc),
        )
        return []

    raw_items = raw.get("items")
    if not isinstance(raw_items, list):
        return []

    rows: list[dict[str, Any]] = []
    for entry in raw_items:
        if not isinstance(entry, Mapping):
            continue
        row = _item_to_row(entry)
        if row is not None:
            rows.append(row)
            if len(rows) >= max_items:
                break
    return rows
