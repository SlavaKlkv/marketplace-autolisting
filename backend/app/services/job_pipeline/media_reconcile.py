"""Job-level привязка медиа по SKU в имени файла и подавление ложных photo-товаров.

Порядок обработки файлов не гарантирован: фото AUD-001.jpg может создать карточку
раньше прайса. После всех документов сверяем stem имени с source_product_code /
manufacturer_model_code и переносим media на каталожный товар.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import PurePosixPath
import re
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.logging_config import get_logger
from app.models import Product, ProductMedia, SourceDocument

logger = get_logger(__name__)

_SKU_STEM_RE = re.compile(
    r"^(?P<code>[A-Za-z]{1,8}[-_]?\d{2,6}(?:[-_][A-Za-z0-9]+)?)$",
)
_SYNTHETIC_CODE_RE = re.compile(r"^(?:IMG|P)\d{4,}$", re.IGNORECASE)


@dataclass(slots=True)
class MediaReconcileResult:
    """Итог reconcile: сколько media перенесено и сколько товаров подавлено."""

    media_relinked: int = 0
    products_suppressed: int = 0
    details: list[dict[str, Any]] = field(default_factory=list)


def _normalize_key(value: str | None) -> str:
    if not value:
        return ""
    return re.sub(r"[^a-zа-яё0-9]+", "", value.strip().lower())


def _stem_sku_candidates(filename: str | None) -> list[str]:
    """Кандидаты SKU из имени файла: AUD-001.jpg → AUD-001."""
    if not filename:
        return []
    stem = PurePosixPath(filename).stem.strip()
    if not stem:
        return []
    candidates = [stem]
    match = _SKU_STEM_RE.match(stem)
    if match:
        candidates.append(match.group("code"))
    return list(dict.fromkeys(candidates))


def _product_identity_keys(product: Product) -> set[str]:
    keys: set[str] = set()
    for value in (product.source_product_code, product.manufacturer_model_code):
        normalized = _normalize_key(value)
        if normalized:
            keys.add(normalized)
    return keys


def _is_photo_invented_product(product: Product) -> bool:
    """Товар, похожий на изобретённый из одиночного фото (без SKU каталога)."""
    code = (product.source_product_code or "").strip()
    if code and _SYNTHETIC_CODE_RE.match(code):
        return True
    if not code and product.manufacturer_model_code:
        # VLM часто пишет model с фото, SKU пустой
        return True
    return False


def reconcile_sku_named_media(session: Session, *, job_id: UUID) -> MediaReconcileResult:
    """Переносит media с photo-товаров на каталожные SKU и помечает photo-товары как не-карточки."""
    products = list(
        session.execute(
            select(Product).where(Product.processing_job_id == job_id).order_by(Product.created_at)
        ).scalars()
    )
    if len(products) < 2:
        return MediaReconcileResult()

    documents = {
        doc.id: doc
        for doc in session.execute(select(SourceDocument).where(SourceDocument.processing_job_id == job_id)).scalars()
    }
    media_rows = list(session.execute(select(ProductMedia).where(ProductMedia.processing_job_id == job_id)).scalars())
    media_by_product: dict[UUID, list[ProductMedia]] = {}
    for media in media_rows:
        if media.product_id is not None:
            media_by_product.setdefault(media.product_id, []).append(media)

    catalog_index: dict[str, Product] = {}
    for product in products:
        if _is_photo_invented_product(product):
            continue
        for key in _product_identity_keys(product):
            catalog_index.setdefault(key, product)

    result = MediaReconcileResult()
    for product in products:
        if not _is_photo_invented_product(product):
            continue
        # Ищем документ-источник через media.source_document_id
        source_doc: SourceDocument | None = None
        for media in media_by_product.get(product.id, []):
            if media.source_document_id and media.source_document_id in documents:
                source_doc = documents[media.source_document_id]
                break
        if source_doc is None:
            continue
        mime = (source_doc.detected_mime_type or source_doc.declared_mime_type or "").lower()
        if not mime.startswith("image/"):
            continue
        target: Product | None = None
        matched_stem = None
        for stem in _stem_sku_candidates(source_doc.original_filename):
            key = _normalize_key(stem)
            if key and key in catalog_index and catalog_index[key].id != product.id:
                target = catalog_index[key]
                matched_stem = stem
                break
        if target is None:
            continue

        for media in media_by_product.get(product.id, []):
            media.product_id = target.id
            result.media_relinked += 1

        meta = dict(product.source_metadata_raw or {})
        meta["card_suppressed"] = True
        meta["card_suppress_reason"] = "sku_filename_media_only"
        meta["merged_into_product_id"] = str(target.id)
        meta["matched_filename_stem"] = matched_stem
        product.source_metadata_raw = meta
        result.products_suppressed += 1
        result.details.append(
            {
                "from_product_id": str(product.id),
                "to_product_id": str(target.id),
                "filename": source_doc.original_filename,
                "stem": matched_stem,
            }
        )
        logger.info(
            "media_reconcile_sku_filename",
            job_id=str(job_id),
            from_product_id=str(product.id),
            to_product_id=str(target.id),
            filename=source_doc.original_filename,
        )

    return result


def is_card_suppressed(product: Product) -> bool:
    """Товар помечен как не подлежащий карточке (media-only / служебный)."""
    meta = product.source_metadata_raw or {}
    return bool(meta.get("card_suppressed"))


def find_catalog_product_for_image_filename(
    session: Session,
    *,
    job_id: UUID,
    filename: str | None,
) -> Product | None:
    """Если stem файла совпадает с SKU уже извлечённого товара — вернуть его (media-only path)."""
    candidates = _stem_sku_candidates(filename)
    if not candidates:
        return None
    wanted = {_normalize_key(stem) for stem in candidates if _normalize_key(stem)}
    if not wanted:
        return None
    for product in session.execute(select(Product).where(Product.processing_job_id == job_id)).scalars():
        if _is_photo_invented_product(product):
            continue
        if _product_identity_keys(product) & wanted:
            return product
    return None
