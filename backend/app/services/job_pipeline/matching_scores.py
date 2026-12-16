"""Детерминированные и LLM-оценки совпадения товаров."""

from __future__ import annotations

from decimal import Decimal
import re
from typing import Any

from app.logging_config import get_logger
from app.models import Product
from app.services.job_pipeline.matching_constants import TOKEN_RE

logger = get_logger(__name__)

_SYNTHETIC_SKU_RE = re.compile(r"(?:IMG|P)\d{4,}", re.IGNORECASE)


def _normalize_key(value: str | None) -> str:
    """Нормализует строковый идентификатор для точного сопоставления."""
    if not value:
        return ""
    return re.sub(r"[^a-zа-яё0-9]+", "", value.strip().lower())


def _is_synthetic_sku(value: str | None) -> bool:
    """Синтетический код фото/страницы (IMG0001, P0001) — не коммерческий артикул."""
    return bool(value and _SYNTHETIC_SKU_RE.fullmatch(value.strip()))


def _stem_token(token: str) -> str:
    """Грубый стемминг множественного числа для латиницы: sneakers → sneaker, boxes → box."""
    if len(token) < 4 or not token.isascii() or not token.isalpha():
        return token
    if token.endswith("ies") and len(token) > 4:
        return token[:-3] + "y"
    if token.endswith("es") and token.endswith(("shes", "ches", "xes", "zes")):
        return token[:-2]
    if token.endswith("s") and not token.endswith("ss"):
        return token[:-1]
    return token


def _tokenize(value: str | None) -> set[str]:
    """Извлекает значимые токены из названия/описания товара (со стеммингом множественного)."""
    if not value:
        return set()
    return {_stem_token(match.group(0).lower()) for match in TOKEN_RE.finditer(value)}


def _exact_sku_match(left: Product, right: Product) -> bool:
    """Одинаковый несинтетический source_product_code."""
    if not left.source_product_code or not right.source_product_code:
        return False
    if _is_synthetic_sku(left.source_product_code) or _is_synthetic_sku(right.source_product_code):
        return False
    return _normalize_key(left.source_product_code) == _normalize_key(right.source_product_code)


def _exact_gtin_match(left: Product, right: Product) -> bool:
    """Одинаковый GTIN у обоих товаров."""
    return bool(left.gtin and right.gtin and _normalize_key(left.gtin) == _normalize_key(right.gtin))


def _model_codes_compatible(left: str | None, right: str | None) -> bool:
    """Модельные коды совместимы: равны или один — префикс/суффикс другого (NV-AUD-001 vs AUD-001)."""
    left_key = _normalize_key(left)
    right_key = _normalize_key(right)
    if not left_key or not right_key:
        return True
    if left_key == right_key:
        return True
    return left_key.endswith(right_key) or right_key.endswith(left_key)


def _has_conflicting_exact_identity(left: Product, right: Product) -> bool:
    """True, если жёсткие идентификаторы противоречат и нет общего сильного ключа.

    Общий SKU/GTIN важнее шумных manufacturer_model_code из разных источников
    (каталог пишет NV-AUD-001, прайс — AUD-001).
    """
    if _exact_sku_match(left, right) or _exact_gtin_match(left, right):
        return False
    if left.gtin and right.gtin and _normalize_key(left.gtin) != _normalize_key(right.gtin):
        return True
    if (
        left.source_product_code
        and right.source_product_code
        and not _is_synthetic_sku(left.source_product_code)
        and not _is_synthetic_sku(right.source_product_code)
        and _normalize_key(left.source_product_code) != _normalize_key(right.source_product_code)
    ):
        return True
    if (
        left.manufacturer_model_code
        and right.manufacturer_model_code
        and not _model_codes_compatible(left.manufacturer_model_code, right.manufacturer_model_code)
    ):
        return True
    return False


def _same_brand(left: Product, right: Product) -> bool:
    """Обе стороны имеют бренд, и он нормализованно совпадает."""
    return bool(
        left.brand_name and right.brand_name and _normalize_key(left.brand_name) == _normalize_key(right.brand_name)
    )


def _strong_identity_score(left: Product, right: Product) -> tuple[Decimal, str] | None:
    """Оценка по сильным сигналам: GTIN, SKU, бренд+модель при совместимых veto."""
    if _exact_gtin_match(left, right):
        return Decimal("0.99"), "Exact GTIN match"
    if _exact_sku_match(left, right):
        return Decimal("0.98"), "Exact source_product_code match"
    if (
        left.brand_name
        and right.brand_name
        and left.manufacturer_model_code
        and right.manufacturer_model_code
        and _same_brand(left, right)
        and _model_codes_compatible(left.manufacturer_model_code, right.manufacturer_model_code)
    ):
        return Decimal("0.96"), "Exact brand + model_code match"
    return None


def _title_score(left: Product, right: Product) -> tuple[Decimal, str] | None:
    """Оценка по заголовкам: точное совпадение или token overlap с бонусом бренда."""
    left_title = _normalize_key(left.title_normalized or left.title_raw)
    right_title = _normalize_key(right.title_normalized or right.title_raw)
    if left_title and right_title and left_title == right_title:
        # Два photo-stub с одинаковым названием — ракурсы одного товара (порог фото 0.80).
        if _is_photo_angle_pair(left, right):
            return Decimal("0.86"), "Exact normalized title of photo angles"
        return Decimal("0.75"), "Exact normalized title; identity needs confirmation"

    left_tokens = _tokenize(left.title_normalized or left.title_raw)
    right_tokens = _tokenize(right.title_normalized or right.title_raw)
    if left_tokens and right_tokens:
        jaccard = len(left_tokens & right_tokens) / len(left_tokens | right_tokens)
        score = min(0.84, jaccard + (0.12 if _same_brand(left, right) else 0.0))
        if score >= 0.45:
            return Decimal(f"{score:.4f}"), f"Token overlap ({jaccard:.2f})"
    return None


def _deterministic_score(left: Product, right: Product) -> tuple[Decimal, str] | None:
    """Детерминированная оценка совпадения: сильная идентичность раньше мягких veto."""
    # Жёсткий veto только по конфликтующему GTIN.
    if left.gtin and right.gtin and _normalize_key(left.gtin) != _normalize_key(right.gtin):
        return None

    strong = _strong_identity_score(left, right)
    if strong is not None:
        return strong

    # Ниже — слабые сигналы; brand/model veto не должны убивать exact SKU выше.
    if left.brand_name and right.brand_name and not _same_brand(left, right):
        return None
    if (
        left.manufacturer_model_code
        and right.manufacturer_model_code
        and not _model_codes_compatible(left.manufacturer_model_code, right.manufacturer_model_code)
    ):
        return None
    return _title_score(left, right)


def _is_photo_invented_product(product: Product) -> bool:
    """Товар, похожий на изобретённый из одиночного фото (без каталожного SKU/цены)."""
    meta = product.source_metadata_raw or {}
    if meta.get("origin_image_document_id") or meta.get("filename_sku"):
        return True
    code = (product.source_product_code or "").strip()
    if code and _is_synthetic_sku(code):
        return True
    if not code and product.manufacturer_model_code and product.source_price_amount is None:
        return True
    return False


def _is_catalog_anchor(product: Product) -> bool:
    """Каталожный якорь: коммерческий SKU и/или цена из таблицы."""
    if product.source_price_amount is not None:
        return True
    code = (product.source_product_code or "").strip()
    return bool(code and not _is_synthetic_sku(code))


def _is_photo_catalog_pair(left: Product, right: Product) -> bool:
    """Одна сторона — photo-stub, другая — каталог с SKU/ценой."""
    return (_is_photo_invented_product(left) and _is_catalog_anchor(right)) or (
        _is_photo_invented_product(right) and _is_catalog_anchor(left)
    )


def _is_photo_angle_pair(left: Product, right: Product) -> bool:
    """Оба — photo-stub без каталожного якоря (разные ракурсы одного товара)."""
    return (
        _is_photo_invented_product(left)
        and _is_photo_invented_product(right)
        and not _is_catalog_anchor(left)
        and not _is_catalog_anchor(right)
    )


_IMAGE_FILENAME_EXTS = frozenset({"jpg", "jpeg", "png", "webp", "tif", "tiff", "gif", "heic", "bmp"})


def _photo_series_parts(filename: str | None) -> tuple[str, str] | None:
    """База серии + stem, только для нумерованных image-кадров: oppo-k1-photo-01 → (oppok1, …)."""
    if not filename:
        return None
    name = filename.rsplit("/", 1)[-1].strip()
    if "." not in name:
        return None
    stem, ext = name.rsplit(".", 1)
    if ext.lower() not in _IMAGE_FILENAME_EXTS:
        return None
    stem = stem.strip()
    if not stem:
        return None
    # Снимаем хвост нумерации кадра (-01, _2, photo3); без снятого суффикса — не серия.
    stripped = re.sub(r"(?:[-_]?(?:photo|img|image|pic|view))?[-_]?\d{1,3}$", "", stem, flags=re.IGNORECASE)
    stripped = stripped.rstrip("-_")
    if not stripped or stripped == stem:
        return None
    return _normalize_key(stripped), stem


def _filename_series_match_score(left_names: list[str], right_names: list[str]) -> tuple[Decimal, str] | None:
    """Одинаковая серия имён файлов (ракурсы): oppo-k1-photo-01 ↔ oppo-k1-photo-02."""
    left_parts = [parts for name in left_names if (parts := _photo_series_parts(name)) is not None]
    right_parts = [parts for name in right_names if (parts := _photo_series_parts(name)) is not None]
    for left_base, left_stem in left_parts:
        for right_base, right_stem in right_parts:
            if left_base == right_base and left_stem != right_stem:
                return Decimal("0.92"), f"Same photo filename series ({left_base})"
    return None


def _filename_match_score(product: Product, filenames: list[str]) -> tuple[Decimal, str] | None:
    """Сопоставляет явный артикул/модель товара с именем фотографии."""
    code = _normalize_key(product.source_product_code)
    model = _normalize_key(product.manufacturer_model_code)
    brand = _normalize_key(product.brand_name)
    for filename in filenames:
        stem = _normalize_key(filename.rsplit(".", 1)[0])
        if not stem:
            continue
        if code and len(code) >= 4 and not re.fullmatch(r"(?:img|p)\d{4,}", code) and code in stem:
            return Decimal("0.95"), "SKU in image filename"
        # Короткий model (K1) только вместе с брендом в имени: oppo-k1-photo-01.
        if model and model in stem:
            if len(model) >= 4 or (brand and brand in stem):
                return Decimal("0.90"), "Model code in image filename"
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
        "Use confidence >= 0.85 only if it is clearly the same catalog product. "
        "Use confidence >= 0.80 when both sides are photos/alternate views of the same product "
        "(different angles, empty or synthetic SKU) or photo vs catalog of the same item. "
        "Different camera angles of the same item (front/side/rear/top, sole/outsole close-up, "
        "detail) are the SAME product when model, color, material and construction match — "
        "return >= 0.80 for them instead of treating the angle as a different product. "
        "Use 0.55..0.79 when products look similar and need user confirmation."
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
            _exact_gtin_match(new_product, matched),
            _exact_sku_match(new_product, matched),
        )
    ):
        confidence = min(confidence, Decimal("0.84"))
    return matched, confidence, rationale
