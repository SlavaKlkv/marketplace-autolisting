"""Нарезка фото товаров по `box_2d` и сопоставление с комплектациями."""

from __future__ import annotations

from dataclasses import dataclass
from io import BytesIO
import re
from typing import Any
from uuid import UUID

from PIL import Image, ImageOps

from app.models import Product, ProductVariant

_MIN_CROP_SIDE_PX = 40
_AUTO_ATTACH_CONFIDENCE = 0.70
_CODE_NORM_RE = re.compile(r"[^a-zа-яё0-9]+", re.IGNORECASE)
_SERIES_PREFIX_RE = re.compile(r"^([a-zа-яё]*\d{2,})[-_/]", re.IGNORECASE)


@dataclass(frozen=True, slots=True)
class RegionMatchResult:
    """Результат сопоставления вырезанного региона с товарами и вариантами задачи."""

    product_ids: tuple[UUID, ...]
    variant_ids: dict[UUID, UUID | None]
    reason: str
    needs_clarification: bool


def _norm(value: str | None) -> str:
    if not value:
        return ""
    return _CODE_NORM_RE.sub("", value.strip().lower())


def _series_prefix(value: str | None) -> str:
    if not value:
        return ""
    match = _SERIES_PREFIX_RE.match(value.strip())
    return _norm(match.group(1)) if match else ""


def crop_image_region(
    image_bytes: bytes,
    box_2d: list[int] | tuple[int, int, int, int],
    *,
    padding_ratio: float = 0.015,
) -> bytes | None:
    """Вырезает прямоугольник `box_2d=[ymin, xmin, ymax, xmax]` (0..1000) из изображения."""
    if len(box_2d) != 4:
        return None
    ymin, xmin, ymax, xmax = (max(0, min(1000, int(v))) for v in box_2d)
    if ymax <= ymin or xmax <= xmin:
        return None

    with Image.open(BytesIO(image_bytes)) as opened:
        img = ImageOps.exif_transpose(opened).convert("RGB")
        width, height = img.size
        left = int(width * xmin / 1000.0)
        top = int(height * ymin / 1000.0)
        right = int(width * xmax / 1000.0)
        bottom = int(height * ymax / 1000.0)

        pad_x = int((right - left) * padding_ratio)
        pad_y = int((bottom - top) * padding_ratio)
        left = max(0, left - pad_x)
        top = max(0, top - pad_y)
        right = min(width, right + pad_x)
        bottom = min(height, bottom + pad_y)

        if (right - left) < _MIN_CROP_SIDE_PX or (bottom - top) < _MIN_CROP_SIDE_PX:
            return None

        cropped = img.crop((left, top, right, bottom))
        buf = BytesIO()
        cropped.save(buf, format="JPEG", quality=92, optimize=True)
        return buf.getvalue()


def _match_variant_for_product(
    variant_hint: str,
    variants: list[ProductVariant],
) -> UUID | None:
    """Подбирает конкретную комплектацию (`variant_id`) по текстовой подсказке VLM."""
    if not variant_hint or not variants:
        return None
    hint_tokens = {tok for tok in re.findall(r"[a-zа-яё0-9]+", variant_hint.lower()) if len(tok) >= 2}
    if not hint_tokens:
        return None

    best_id: UUID | None = None
    best_hits = 0
    tie = False
    for variant in variants:
        haystack_parts = [
            variant.source_product_code or "",
            variant.title_raw or "",
            variant.color or "",
            variant.material or "",
            variant.configuration or "",
            " ".join(str(v) for v in (variant.dimensions or {}).values()),
            " ".join(str(v) for v in (variant.attributes or {}).values()),
        ]
        variant_tokens = {
            tok for tok in re.findall(r"[a-zа-яё0-9]+", " ".join(haystack_parts).lower()) if len(tok) >= 2
        }
        hits = len(hint_tokens & variant_tokens)
        if hits > best_hits:
            best_hits = hits
            best_id = variant.id
            tie = False
        elif hits == best_hits and hits > 0:
            tie = True
    return None if tie or best_hits == 0 else best_id


def match_region_to_products(
    region: dict[str, Any],
    products: list[Product],
    variants_by_product: dict[UUID, list[ProductVariant]] | None = None,
    preferred_product_ids: tuple[UUID, ...] | list[UUID] | None = None,
) -> RegionMatchResult:
    """Сопоставляет вырезанный регион со всеми товарами и комплектациями задачи.

    `preferred_product_ids` — товары, распознанные из того же документа-изображения
    (коллажа). Если у региона нет кодов/серии (у фото ракурсов их обычно нет), а в
    задаче несколько товаров, регион относится к товару своего документа, а не уходит
    в уточнение.
    """
    if not products:
        return RegionMatchResult((), {}, "no_products", False)

    confidence = float(region.get("confidence") or 0.0)
    raw_codes = region.get("product_codes") or []
    norm_codes = [_norm(str(c)) for c in raw_codes if _norm(str(c))]
    variant_hint = str(region.get("variant_hint") or "").strip()
    variants_map = variants_by_product or {}

    exact_matches: list[Product] = []
    series_matches: list[Product] = []

    for product in products:
        p_codes = {
            _norm(product.source_product_code),
            _norm(product.manufacturer_model_code),
        }
        p_codes.discard("")
        p_title = _norm(product.title_raw)
        p_series = {
            _series_prefix(product.source_product_code),
            _series_prefix(product.manufacturer_model_code),
        }
        p_series.discard("")

        if any(code in p_codes or (len(code) >= 3 and code in p_title) for code in norm_codes):
            exact_matches.append(product)
        elif any(code in p_series for code in norm_codes):
            series_matches.append(product)

    matched = exact_matches or series_matches
    if not matched and len(products) == 1 and confidence >= _AUTO_ATTACH_CONFIDENCE:
        matched = [products[0]]
    if not matched and preferred_product_ids:
        preferred_set = set(preferred_product_ids)
        matched = [item for item in products if item.id in preferred_set]

    if not matched:
        return RegionMatchResult((), {}, "unmatched_region", True)

    if confidence < _AUTO_ATTACH_CONFIDENCE:
        return RegionMatchResult(
            tuple(item.id for item in matched),
            {},
            "low_confidence",
            True,
        )

    variant_ids = {item.id: _match_variant_for_product(variant_hint, variants_map.get(item.id, [])) for item in matched}
    return RegionMatchResult(
        product_ids=tuple(item.id for item in matched),
        variant_ids=variant_ids,
        reason="exact_or_series_match",
        needs_clarification=False,
    )
