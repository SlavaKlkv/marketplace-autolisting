"""Нарезка фото товаров по `box_2d`, очистка фона (`rembg`) и сопоставление с комплектациями."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FuturesTimeout
from dataclasses import dataclass
from io import BytesIO
import re
from typing import Any
from uuid import UUID

from PIL import Image, ImageOps

from app.logging_config import get_logger
from app.models import Product, ProductVariant

logger = get_logger(__name__)

_MIN_CROP_SIDE_PX = 40
_BG_REMOVE_ROLES: frozenset[str] = frozenset({"main", "hero", "front", "angle", "detail", "kit_part", "product"})
_AUTO_ATTACH_CONFIDENCE = 0.70
# Скачивание весов rembg (~1GB) не должно подвешивать разбор файла на минуты.
_REMBG_TIMEOUT_SECONDS = 25.0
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


def _compose_on_white(rgba_image: Image.Image, *, padding_ratio: float = 0.06) -> bytes | None:
    """Обрезает прозрачные поля и центрирует вырезанный товар на чистом белом фоне."""
    alpha = rgba_image.getchannel("A")
    bbox = alpha.getbbox()
    if bbox is None:
        return None

    total_pixels = max(1, rgba_image.width * rgba_image.height)
    opaque_pixels = sum(1 for value in alpha.tobytes() if value > 24)
    coverage = opaque_pixels / total_pixels
    if coverage < 0.04 or coverage > 0.99:
        return None

    tight = rgba_image.crop(bbox)
    pad = max(8, int(max(tight.width, tight.height) * padding_ratio))
    canvas_w = tight.width + pad * 2
    canvas_h = tight.height + pad * 2
    canvas = Image.new("RGB", (canvas_w, canvas_h), (255, 255, 255))
    canvas.paste(tight, (pad, pad), mask=tight.getchannel("A"))
    buf = BytesIO()
    canvas.save(buf, format="JPEG", quality=92, optimize=True)
    return buf.getvalue()


def clean_product_image(
    image_bytes: bytes,
    *,
    role: str = "main",
    remove_background: bool = True,
) -> tuple[bytes, bool]:
    """Удаляет фон и шумы через локальный `rembg` для фото товаров; при сбое возвращает исходный кроп."""
    if not remove_background or role.strip().lower() not in _BG_REMOVE_ROLES:
        return image_bytes, False

    try:
        from rembg import remove as rembg_remove
    except Exception as exc:  # noqa: BLE001
        logger.debug("rembg_unavailable", error=str(exc))
        return image_bytes, False

    try:
        with ThreadPoolExecutor(max_workers=1) as executor:
            future = executor.submit(rembg_remove, image_bytes)
            try:
                cutout_bytes = future.result(timeout=_REMBG_TIMEOUT_SECONDS)
            except FuturesTimeout:
                future.cancel()
                logger.warning("rembg_cutout_timeout", timeout_seconds=_REMBG_TIMEOUT_SECONDS)
                return image_bytes, False
        if not isinstance(cutout_bytes, (bytes, bytearray)):
            return image_bytes, False
        with Image.open(BytesIO(bytes(cutout_bytes))) as opened:
            composed = _compose_on_white(opened.convert("RGBA"))
            if composed is not None:
                return composed, True
    except Exception as exc:  # noqa: BLE001
        logger.warning("rembg_cutout_failed", error=str(exc))
    return image_bytes, False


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
) -> RegionMatchResult:
    """Сопоставляет вырезанный регион со всеми товарами и комплектациями задачи."""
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
