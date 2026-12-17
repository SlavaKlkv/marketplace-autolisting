"""Промпт, разбор JSON и нормализация товаров, извлечённых VLM."""

from __future__ import annotations

from pathlib import Path
import re
from typing import Any

from app.domain.normalization import format_money_amount, normalize_currency, parse_decimal_amount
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

# Имена вроде photo.jpg / IMG_1234 не описывают товар — не подсказывать их модели.
_GENERIC_IMAGE_STEMS = frozenset(
    {
        "photo",
        "image",
        "img",
        "picture",
        "pic",
        "scan",
        "untitled",
        "file",
        "upload",
        "document",
        "attachment",
        "telegram",
        "tg",
    }
)
_GENERIC_IMAGE_STEM_RE = re.compile(
    r"^(?:photo|image|img|pic|picture|scan|dsc|telegram|tg|untitled|file|upload)"
    r"[_\-.]?\d*$",
    re.IGNORECASE,
)

_PRODUCT_PHOTO_PROMPT = (
    " This is a standalone product photograph (not a multi-product catalog page). "
    "Identify the physical product visible in the image: product type, visible brand/logo, "
    "color, material, form factor, and any readable model markings. "
    "title MUST name the product itself (e.g. 'Black over-ear headphones'), never the media "
    "container (JPEG/PNG/file/photograph/image). "
    "NEVER invent a product from filename, file format, MIME type, or that the input is a digital photo. "
    "If a single clear product is shown, return exactly one products[] entry. "
    "description MUST be marketplace product copy for a buyer (type, brand, use, key visible traits) — "
    "NOT a photo caption. Do NOT mention background/backdrop/studio/white surface, camera framing, "
    "file/format, or spell out logo letters (never 'letter b' / 'logo in the shape of…'). "
    "Put scene-only notes in visual_summary on the main image_regions entry, never in description."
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
    "1) Extract every real product described on the page, even when it is described only by text "
    "(a product label, spec table, price list or a single-product info panel) — a product does NOT require a photo. "
    "Do not turn page headers, footers, titles, section headings or generic text lines into separate products. "
    '2) Leave any missing or unreadable field as empty string "" — NEVER invent prices, SKUs, or codes. '
    "3) Use concise descriptive titles in the source or English language. "
    "Product description must be buyer-facing product copy, not a scene/file caption: "
    "do not mention photo background, white backdrop, studio setup, file type, or spell out logo letters. "
    "4) Separate photos from text strictly: a product photo is ONLY the photographic region showing the physical "
    "item itself. Text blocks, titles, price/spec tables, bullet lists, dimension callouts, logos and body copy "
    "are NOT photos. image_regions MUST crop out text: never include text columns, captions or tables inside a "
    "photo box, and never return a box that is mostly text (e.g. a text block or a photo raster that also "
    "contains printed words/drawings). Add one entry to image_regions per distinct product photo with normalized "
    "box_2d [ymin, xmin, ymax, xmax] in 0..1000 tightly framing just the visible product (or the clean photo "
    "frame) without page margins, text or tables. "
    "When a page mixes photos and text, keep photos and text separate: a text-only region belongs to noise, "
    "not to main/angle/detail/kit_part. "
    "If a photo is embedded beside text, frame only the product/photo portion, not the surrounding copy. "
    "Cards display every photo in a 3:4 portrait zone (height = width * 4 / 3) with contain-fit, and the crop "
    "is used as-is without extra padding. For a photo on a plain, uniform studio background the box_2d MUST "
    "be a 3:4 portrait rectangle (0.75 * (xmax - xmin) == (ymax - ymin), i.e. height/width = 4/3) that keeps "
    "breathing room around the product and leaves its whole outline (legs, corners, cast shadows) inside the "
    "frame; never shrink the box to a tight contour of the product and never cut the product at the box edge. "
    "If the photo shows a plain background larger than 3:4, prefer cropping to the largest 3:4 rectangle "
    "containing the product with even margins; if the photo is wider than 3:4, still use a 3:4 box that "
    "covers the product completely. Use the actual photo frame only when the background is part of the scene "
    "(room, collage, perspective shot); in that case the box should still be close to 3:4 when possible. "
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


def _is_generic_image_filename(filename: str | None) -> bool:
    """True для служебных имён вроде photo.jpg / IMG_0001, не несущих товарного смысла."""
    if not filename:
        return True
    stem = Path(filename).stem.strip()
    if not stem:
        return True
    lowered = stem.lower()
    if lowered in _GENERIC_IMAGE_STEMS:
        return True
    return _GENERIC_IMAGE_STEM_RE.fullmatch(stem) is not None


def _build_extraction_prompt(filename: str | None, page_number: int | None) -> str:
    """Формирует промпт извлечения товаров с контекстом файла и страницы."""
    # page_number=None → одиночное изображение (Telegram photo / JPEG upload), не страница PDF.
    standalone_photo = page_number is None
    prompt = f"{_EXTRACTION_PROMPT}{_PRODUCT_PHOTO_PROMPT}" if standalone_photo else _EXTRACTION_PROMPT
    context_parts: list[str] = []
    if filename and not _is_generic_image_filename(filename):
        context_parts.append(f"file={filename}")
    if page_number is not None:
        context_parts.append(f"page={page_number}")
    if not context_parts:
        return prompt
    return f"{prompt} Context: {', '.join(context_parts)}."


def _clean_ambiguity_options(raw_options: Any) -> list[str]:
    """Нормализует варианты ответа неоднозначности: уникальные непустые строки."""
    options: list[str] = []
    if isinstance(raw_options, list):
        for opt in raw_options:
            opt_text = " ".join(str(opt).split()).strip()
            if opt_text and opt_text not in options:
                options.append(opt_text)
    return options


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
        options = _clean_ambiguity_options(entry.get("options"))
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


_SCENE_CAPTION_SENTENCE_RE = re.compile(
    r"(?is)(?:^|[.!?]\s+)("
    r"[^.!?]*(?:белый|белом|white)\s+(?:фон|фоне|background|backdrop)[^.!?]*"
    r"|[^.?]*(?:представлен|показан|снят|лежит)\s+на\s+[^.!?]*фон[^.!?]*"
    r"|[^.?]*(?:studio|студийн)[^.!?]*"
    r"|[^.?]*(?:jpeg|png|photograph|digital\s+photo|цифров\w*\s+фото)[^.!?]*"
    r"|[^.?]*(?:логотип\w*\s+в\s+виде\s+букв|letter\s+[\"'«]?[a-zа-я]|"
    r"букв\w*\s+[«\"']?[a-zа-яё])[^.!?]*"
    r")(?=[.!?]|$)"
)


def _strip_scene_caption_noise(text: str) -> str:
    """Убирает из description сценовые/файловые фразы («белый фон», «буква b»)."""
    cleaned = _SCENE_CAPTION_SENTENCE_RE.sub(".", text)
    cleaned = re.sub(r"\s*\.\s*\.", ".", cleaned)
    cleaned = " ".join(cleaned.replace("..", ".").split()).strip(" .")
    return cleaned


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
        if field == "description":
            text = _strip_scene_caption_noise(text)
            if not text:
                continue
        item[field] = text

    if "title" not in item:
        # Текстовая строка товара без названия (например, только артикул/цена/размеры):
        # название собираем из кода и/или характеристик, иначе запись молча терялась.
        fallback_title = _fallback_product_title(item)
        if not fallback_title:
            return None
        item["title"] = fallback_title

    ambiguities = _clean_ambiguities(raw.get("ambiguities"))
    if ambiguities:
        item["ambiguities"] = ambiguities

    _normalize_price_currency(item)
    return item


def _fallback_product_title(item: dict[str, Any]) -> str:
    """Название товара для текстовой записи VLM без title: код товара и/или ключевые характеристики."""
    code = str(item.get("model_code") or "").strip() or str(item.get("source_product_code") or "").strip()
    parts = [code] if code else []
    color = str(item.get("color") or "").strip()
    if color:
        parts.append(color)
    dimensions = str(item.get("dimensions") or "").strip()
    if dimensions:
        parts.append(dimensions)
    return " ".join(parts)[:240]


def _normalize_price_currency(item: dict[str, Any]) -> None:
    """Нормализует price/currency и убирает валюту без валидной цены."""
    currency: str | None = None
    if "currency" in item:
        curr = normalize_currency(item["currency"])
        if curr is None:
            item.pop("currency", None)
        else:
            item["currency"] = curr
            currency = curr
    if "price" in item:
        amount = parse_decimal_amount(item["price"])
        if amount is None or amount <= 0:
            item.pop("price", None)
        else:
            item["price"] = format_money_amount(amount, currency)
    # Если валюта без цены — не держим пустую цену с валютой, но если есть цена без валюты — оставляем
    if "currency" in item and "price" not in item:
        item.pop("currency", None)


def _clean_product_codes(raw_codes: Any) -> list[str]:
    """Нормализует список кодов товара (list или одиночная строка), убирая пустые/служебные."""
    codes: list[str] = []
    if isinstance(raw_codes, list):
        for entry in raw_codes:
            text = " ".join(str(entry).split()).strip()
            if text and text.lower() not in {"null", "none", "n/a", "na", "-"} and text not in codes:
                codes.append(text)
    elif isinstance(raw_codes, str) and raw_codes.strip():
        codes.append(raw_codes.strip())
    return codes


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

    codes = _clean_product_codes(raw.get("product_codes"))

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


def _products_from_image_regions(regions: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Если VLM описал регионы, но не заполнил products — собираем товар из visual_summary."""
    products: list[dict[str, Any]] = []
    seen_titles: set[str] = set()
    for region in regions:
        role = str(region.get("role") or "main").strip().lower()
        if role in {"noise", "dimension_scheme", "packaging"}:
            continue
        summary = " ".join(str(region.get("visual_summary") or "").split()).strip()
        if not summary:
            continue
        title_key = summary.casefold()
        if title_key in seen_titles:
            continue
        seen_titles.add(title_key)
        item: dict[str, Any] = {"title": summary[:240], "description": summary[:2000]}
        codes = region.get("product_codes")
        if isinstance(codes, list) and codes:
            first_code = " ".join(str(codes[0]).split()).strip()
            if first_code:
                item["model_code"] = first_code[:120]
        hint = " ".join(str(region.get("variant_hint") or "").split()).strip()
        if hint:
            item["source_context"] = hint[:2000]
        products.append(item)
    return products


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
    if not cleaned_products and cleaned_regions:
        cleaned_products = _products_from_image_regions(cleaned_regions)
    return cleaned_products, cleaned_regions


def _parse_vlm_products_json(content: str, *, model: str) -> list[dict[str, Any]]:
    """Разбирает JSON-ответ VLM и нормализует список товаров."""
    products, _ = parse_vlm_page_json(content, model=model)
    return products
