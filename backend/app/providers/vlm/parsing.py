"""Промпт, разбор JSON и нормализация товаров, извлечённых VLM."""

from __future__ import annotations

from typing import Any

from app.domain.normalization import normalize_currency, parse_decimal_amount
from app.providers.openrouter import _extract_json_object

_VLM_PRODUCT_FIELDS: tuple[str, ...] = (
    "title",
    "model_code",
    "source_product_code",
    "brand",
    "price",
    "currency",
    "description",
    "dimensions",
    "material",
    "color",
    "category",
)

_EXTRACTION_PROMPT = (
    "Extract all products visible on this catalog page or product image. "
    "Return ONLY a JSON object of shape: "
    '{"products": [{"title": "", "model_code": "", "source_product_code": "", '
    '"brand": "", "price": "", "currency": "", "description": "", '
    '"dimensions": "", "material": "", "color": "", "category": ""}]}. '
    "Rules: "
    '1) Include only real products actually shown on the page (if none, return {"products": []}). '
    '2) Leave any missing or unreadable field as empty string "" — NEVER invent prices, SKUs, or codes. '
    "3) Use concise descriptive titles in the source or English language."
)


def _build_extraction_prompt(filename: str | None, page_number: int | None) -> str:
    """Формирует промпт извлечения товаров с контекстом файла и страницы."""
    context_parts: list[str] = []
    if filename:
        context_parts.append(f"file={filename}")
    if page_number is not None:
        context_parts.append(f"page={page_number}")
    if not context_parts:
        return _EXTRACTION_PROMPT
    return f"{_EXTRACTION_PROMPT} Context: {', '.join(context_parts)}."


def _clean_vlm_product(raw: Any) -> dict[str, Any] | None:
    """Нормализует одну запись товара из VLM; без title запись отбрасывается."""
    if not isinstance(raw, dict):
        return None
    item: dict[str, Any] = {}
    for field in _VLM_PRODUCT_FIELDS:
        val = raw.get(field)
        if val is None:
            continue
        text = " ".join(str(val).split()).strip()
        if not text or text.lower() in {"null", "none", "n/a", "na", "-"}:
            continue
        item[field] = text

    if "title" not in item:
        return None

    if "price" in item:
        amount = parse_decimal_amount(item["price"])
        if amount is None or amount <= 0:
            item.pop("price", None)
        else:
            item["price"] = format(amount, "f")

    if "currency" in item:
        curr = normalize_currency(item["currency"])
        if curr is None:
            item.pop("currency", None)
        else:
            item["currency"] = curr

    # Если валюта без цены — не держим пустую цену с валютой, но если есть цена без валюты — оставляем
    if "currency" in item and "price" not in item:
        item.pop("currency", None)

    return item


def _parse_vlm_products_json(content: str, *, model: str) -> list[dict[str, Any]]:
    """Разбирает JSON-ответ VLM и нормализует список товаров."""
    parsed = _extract_json_object(content)
    raw_products = parsed.get("products")
    if not isinstance(raw_products, list):
        raise ValueError(f"Ответ VLM ({model}) не содержит список products")
    cleaned: list[dict[str, Any]] = []
    for entry in raw_products:
        normalized = _clean_vlm_product(entry)
        if normalized is not None:
            cleaned.append(normalized)
    return cleaned
