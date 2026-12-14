"""Детерминированные и LLM-оценки совпадения товаров."""

from __future__ import annotations

from decimal import Decimal
import re
from typing import Any

from app.logging_config import get_logger
from app.models import Product
from app.services.job_pipeline.matching_constants import TOKEN_RE

logger = get_logger(__name__)


def _normalize_key(value: str | None) -> str:
    """Нормализует строковый идентификатор для точного сопоставления."""
    if not value:
        return ""
    return re.sub(r"[^a-zа-яё0-9]+", "", value.strip().lower())


def _tokenize(value: str | None) -> set[str]:
    """Извлекает значимые токены из названия/описания товара."""
    if not value:
        return set()
    return {match.group(0).lower() for match in TOKEN_RE.finditer(value)}


def _has_conflicting_exact_identity(left: Product, right: Product) -> bool:
    """Возвращает True, если у двух товаров заполнены и различаются точные идентификаторы."""
    if left.gtin and right.gtin and _normalize_key(left.gtin) != _normalize_key(right.gtin):
        return True
    if (
        left.manufacturer_model_code
        and right.manufacturer_model_code
        and _normalize_key(left.manufacturer_model_code) != _normalize_key(right.manufacturer_model_code)
    ):
        return True
    if (
        left.source_product_code
        and right.source_product_code
        and not re.fullmatch(r"(?:IMG|P)\d{4,}", left.source_product_code, re.IGNORECASE)
        and not re.fullmatch(r"(?:IMG|P)\d{4,}", right.source_product_code, re.IGNORECASE)
        and _normalize_key(left.source_product_code) != _normalize_key(right.source_product_code)
    ):
        return True
    return False


def _deterministic_score(left: Product, right: Product) -> tuple[Decimal, str] | None:
    """Детерминированная оценка совпадения двух товаров без вызова LLM."""
    if left.gtin and right.gtin and _normalize_key(left.gtin) != _normalize_key(right.gtin):
        return None
    if left.brand_name and right.brand_name and _normalize_key(left.brand_name) != _normalize_key(right.brand_name):
        return None
    if (
        left.manufacturer_model_code
        and right.manufacturer_model_code
        and _normalize_key(left.manufacturer_model_code) != _normalize_key(right.manufacturer_model_code)
    ):
        return None
    if left.gtin and right.gtin and _normalize_key(left.gtin) == _normalize_key(right.gtin):
        return Decimal("0.99"), "Exact GTIN match"
    if (
        left.source_product_code
        and right.source_product_code
        and not re.fullmatch(r"(?:IMG|P)\d{4,}", left.source_product_code, re.IGNORECASE)
        and _normalize_key(left.source_product_code) == _normalize_key(right.source_product_code)
    ):
        return Decimal("0.98"), "Exact source_product_code match"
    if (
        left.brand_name
        and right.brand_name
        and left.manufacturer_model_code
        and right.manufacturer_model_code
        and _normalize_key(left.brand_name) == _normalize_key(right.brand_name)
        and _normalize_key(left.manufacturer_model_code) == _normalize_key(right.manufacturer_model_code)
    ):
        return Decimal("0.96"), "Exact brand + model_code match"

    left_title = _normalize_key(left.title_normalized or left.title_raw)
    right_title = _normalize_key(right.title_normalized or right.title_raw)
    if left_title and right_title and left_title == right_title:
        return Decimal("0.75"), "Exact normalized title; identity needs confirmation"

    left_tokens = _tokenize(left.title_normalized or left.title_raw)
    right_tokens = _tokenize(right.title_normalized or right.title_raw)
    if left_tokens and right_tokens:
        union = left_tokens | right_tokens
        jaccard = len(left_tokens & right_tokens) / len(union)
        same_brand = bool(
            left.brand_name and right.brand_name and _normalize_key(left.brand_name) == _normalize_key(right.brand_name)
        )
        score = min(0.84, jaccard + (0.12 if same_brand else 0.0))
        if score >= 0.45:
            return Decimal(f"{score:.4f}"), f"Token overlap ({jaccard:.2f})"
    return None


def _filename_match_score(product: Product, filenames: list[str]) -> tuple[Decimal, str] | None:
    """Сопоставляет явный артикул товара с именем фотографии."""
    code = _normalize_key(product.source_product_code)
    if len(code) < 4 or re.fullmatch(r"(?:img|p)\d{4,}", code):
        return None
    for filename in filenames:
        stem = _normalize_key(filename.rsplit(".", 1)[0])
        if code in stem:
            return Decimal("0.95"), "SKU in image filename"
    return None


def _llm_match_candidate(
    provider: Any,
    *,
    new_product: Product,
    candidates: list[Product],
) -> tuple[Product, Decimal, str] | None:
    """Оценивает совпадение нового товара с кандидатами через LLM-провайдер."""
    if not candidates:
        return None
    candidate_by_id = {str(item.id): item for item in candidates}
    payload = {
        "new_product": {
            "id": str(new_product.id),
            "title": new_product.title_raw or new_product.title_normalized or "",
            "brand": new_product.brand_name or "",
            "sku": new_product.source_product_code or "",
            "model_code": new_product.manufacturer_model_code or "",
            "attributes": dict(new_product.attributes or {}),
        },
        "candidates": [
            {
                "id": str(item.id),
                "title": item.title_raw or item.title_normalized or "",
                "brand": item.brand_name or "",
                "sku": item.source_product_code or "",
                "model_code": item.manufacturer_model_code or "",
                "attributes": dict(item.attributes or {}),
            }
            for item in candidates[:5]
        ],
    }
    prompt = (
        "Compare `new_product` against `candidates` from the same processing job. "
        "Return JSON with keys: `matched_product_id` (string UUID or null), "
        "`confidence` (float 0..1), and `rationale` (short explanation). "
        "Use confidence >= 0.85 only if it is clearly the same product (e.g. another angle or matching spec/text). "
        "Use 0.55..0.84 when products look similar and need user confirmation."
    )
    try:
        response = provider.generate_structured(
            prompt=prompt,
            schema_name="ProductMatchDecision",
            payload=payload,
        )
    except Exception as exc:  # noqa: BLE001
        logger.warning("cross_doc_llm_match_failed", error=str(exc))
        return None
    if not isinstance(response, dict):
        return None
    matched_id = str(response.get("matched_product_id") or "").strip()
    matched = candidate_by_id.get(matched_id)
    if matched is None:
        return None
    try:
        confidence = Decimal(str(response.get("confidence", 0))).quantize(Decimal("0.0001"))
    except Exception:  # noqa: BLE001
        return None
    rationale = str(response.get("rationale") or "LLM match").strip()[:500]
    if not confidence.is_finite() or confidence < 0 or confidence > 1:
        return None
    if not any(
        (
            new_product.gtin and matched.gtin and _normalize_key(new_product.gtin) == _normalize_key(matched.gtin),
            new_product.source_product_code
            and matched.source_product_code
            and not re.fullmatch(r"(?:IMG|P)\d{4,}", new_product.source_product_code, re.IGNORECASE)
            and _normalize_key(new_product.source_product_code) == _normalize_key(matched.source_product_code),
        )
    ):
        confidence = min(confidence, Decimal("0.84"))
    return matched, confidence, rationale
