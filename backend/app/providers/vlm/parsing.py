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
    "source_context",
)

_VALID_IMAGE_ROLES: frozenset[str] = frozenset(
    {"main", "angle", "detail", "kit_part", "dimension_scheme", "packaging", "noise"}
)

_VALID_AMBIGUITY_CATEGORIES: frozenset[str] = frozenset(
    {
        "visual_text_mismatch",
        "kit_boundary_unclear",
        "price_unit_or_scope",
        "variant_attribution",
        "term_ambiguity",
    }
)
_VALID_AMBIGUITY_SEVERITIES: frozenset[str] = frozenset({"blocking", "advisory"})
_MAX_AMBIGUITIES_PER_PRODUCT = 2

_EXTRACTION_PROMPT = (
    "Extract all products and product photo regions visible on this catalog page or image. "
    "Return ONLY a JSON object of shape: "
    '{"products": [{"title": "", "model_code": "", "source_product_code": "", '
    '"brand": "", "price": "", "currency": "", "description": "", '
    '"dimensions": "", "material": "", "color": "", "category": "", "source_context": "", "ambiguities": []}], '
    '"image_regions": [{"box_2d": [0, 0, 1000, 1000], "product_codes": [], '
    '"variant_hint": "", "role": "main", "confidence": 0.9, "visual_summary": ""}]}. '
    "Rules: "
    '1) Include only real products actually shown on the page (if none, return {"products": [], "image_regions": []}). '
    '2) Leave any missing or unreadable field as empty string "" — NEVER invent prices, SKUs, or codes. '
    "3) Use concise descriptive titles in the source or English language. "
    "4) For each distinct product photo on the page, add an entry to image_regions with normalized box_2d "
    "[ymin, xmin, ymax, xmax] in 0..1000 tightly framing the photo without page margins or text tables. "
    "5) Set role to one of: main (full product/kit view), angle (other view), detail (close-up), "
    "kit_part (separate component of a kit), dimension_scheme (technical drawing), "
    "packaging, or noise (logo/decoration/not a product). "
    "6) In product_codes list all matching model_code or source_product_code values (or series prefix if shared); "
    "put size/color/configuration cues in variant_hint; set confidence in 0..1. "
    "7) For multi-part products or kits, list dimensions of ALL included components with their labels in the "
    "dimensions field, not just the primary item's size. "
    "8) After extracting the structured fields, review all remaining text, annotations, callouts, "
    "and visual details on the page that belong to this product and summarize any useful supplementary "
    "information in source_context so downstream text generation can use it without polluting structured attributes. "
    "Transcribe exact values from the page without substituting values from other products. "
    "9) Report genuine semantic ambiguities in ambiguities ONLY when one of 5 categories applies: "
    "visual_text_mismatch (text contradicts photo), kit_boundary_unclear (unclear if a shown/mentioned item is "
    "included in price), price_unit_or_scope (unclear whether price is per unit/kit/sqm), variant_attribution "
    "(cannot reliably assign spec/photo to a SKU), or term_ambiguity (source term has 2+ materially different "
    'product meanings). Each entry: {"category": "...", "field": "...", "question": "...", "options": ["..."], '
    '"default_choice": "...", "severity": "blocking|advisory"}. Return [] when clear; NEVER report stylistic '
    "synonyms; at most 2 highest-impact items per product."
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


def _clean_ambiguities(raw: Any) -> list[dict[str, Any]]:
    """Нормализует и ограничивает список семантических неоднозначностей (макс. 2 на товар)."""
    if not isinstance(raw, list):
        return []
    cleaned: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str]] = set()
    for entry in raw:
        if not isinstance(entry, dict):
            continue
        category = str(entry.get("category") or "").strip().lower()
        field = str(entry.get("field") or "").strip()
        question = " ".join(str(entry.get("question") or "").split()).strip()
        severity = str(entry.get("severity") or "advisory").strip().lower()
        if category not in _VALID_AMBIGUITY_CATEGORIES or not field or not question:
            continue
        if severity not in _VALID_AMBIGUITY_SEVERITIES:
            severity = "advisory"
        dedup_key = (category, field.lower(), question.lower())
        if dedup_key in seen:
            continue
        seen.add(dedup_key)
        raw_options = entry.get("options")
        options: list[str] = []
        if isinstance(raw_options, list):
            for opt in raw_options:
                opt_text = " ".join(str(opt).split()).strip()
                if opt_text and opt_text not in options:
                    options.append(opt_text)
        default_choice = " ".join(str(entry.get("default_choice") or "").split()).strip()
        if not default_choice and options:
            default_choice = options[0]
        cleaned.append(
            {
                "category": category,
                "field": field,
                "question": question,
                "options": options[:4],
                "default_choice": default_choice,
                "severity": severity,
            }
        )
    cleaned.sort(key=lambda item: 0 if item["severity"] == "blocking" else 1)
    return cleaned[:_MAX_AMBIGUITIES_PER_PRODUCT]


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

    ambiguities = _clean_ambiguities(raw.get("ambiguities"))
    if ambiguities:
        item["ambiguities"] = ambiguities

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


def _clean_vlm_image_region(raw: Any) -> dict[str, Any] | None:
    """Нормализует описание региона изображения (`box_2d`, коды, роль, уверенность)."""
    if not isinstance(raw, dict):
        return None
    raw_box = raw.get("box_2d")
    if not isinstance(raw_box, list) or len(raw_box) != 4:
        return None
    try:
        coords = [int(round(float(v))) for v in raw_box]
    except TypeError, ValueError:
        return None
    ymin, xmin, ymax, xmax = (max(0, min(1000, c)) for c in coords)
    if ymax <= ymin or xmax <= xmin:
        return None
    if (ymax - ymin) < 20 or (xmax - xmin) < 20:
        return None

    raw_role = str(raw.get("role") or "main").strip().lower()
    role = raw_role if raw_role in _VALID_IMAGE_ROLES else "main"

    raw_codes = raw.get("product_codes")
    codes: list[str] = []
    if isinstance(raw_codes, list):
        for entry in raw_codes:
            text = " ".join(str(entry).split()).strip()
            if text and text.lower() not in {"null", "none", "n/a", "na", "-"} and text not in codes:
                codes.append(text)
    elif isinstance(raw_codes, str) and raw_codes.strip():
        codes.append(raw_codes.strip())

    raw_conf = raw.get("confidence", 0.5)
    try:
        confidence = max(0.0, min(1.0, float(raw_conf)))
    except TypeError, ValueError:
        confidence = 0.5

    region: dict[str, Any] = {
        "box_2d": [ymin, xmin, ymax, xmax],
        "product_codes": codes,
        "role": role,
        "confidence": round(confidence, 4),
    }
    variant_hint = " ".join(str(raw.get("variant_hint") or "").split()).strip()
    if variant_hint and variant_hint.lower() not in {"null", "none", "n/a", "na", "-"}:
        region["variant_hint"] = variant_hint
    visual_summary = " ".join(str(raw.get("visual_summary") or "").split()).strip()
    if visual_summary and visual_summary.lower() not in {"null", "none", "n/a", "na", "-"}:
        region["visual_summary"] = visual_summary
    return region


def parse_vlm_page_json(content: str, *, model: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Разбирает JSON-ответ VLM и возвращает `(products, image_regions)`."""
    parsed = _extract_json_object(content)
    raw_products = parsed.get("products")
    if not isinstance(raw_products, list):
        raise ValueError(f"Ответ VLM ({model}) не содержит список products")
    cleaned_products: list[dict[str, Any]] = []
    for entry in raw_products:
        normalized = _clean_vlm_product(entry)
        if normalized is not None:
            cleaned_products.append(normalized)

    raw_regions = parsed.get("image_regions")
    cleaned_regions: list[dict[str, Any]] = []
    if isinstance(raw_regions, list):
        for entry in raw_regions:
            normalized_region = _clean_vlm_image_region(entry)
            if normalized_region is not None:
                cleaned_regions.append(normalized_region)
    return cleaned_products, cleaned_regions


def _parse_vlm_products_json(content: str, *, model: str) -> list[dict[str, Any]]:
    """Разбирает JSON-ответ VLM и нормализует список товаров."""
    products, _ = parse_vlm_page_json(content, model=model)
    return products
