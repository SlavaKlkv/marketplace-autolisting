"""Job-level привязка медиа по SKU в имени файла и подавление ложных photo-товаров.

Порядок обработки файлов не гарантирован: фото AUD-001.jpg может создать карточку
раньше прайса. После всех документов сверяем stem имени с source_product_code /
manufacturer_model_code и переносим media на каталожный товар.

Identity enrichment (model→SKU) не должен оставлять VLM-изобретения вроде HD 590
как отдельную карточку, если файл назван артикулом каталога.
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


def filename_sku_from_original_name(filename: str | None) -> str | None:
    """Возвращает коммерческий SKU из имени файла, если stem похож на артикул."""
    for stem in _stem_sku_candidates(filename):
        if _SKU_STEM_RE.match(stem):
            return stem
    return None


def _product_identity_keys(product: Product) -> set[str]:
    keys: set[str] = set()
    for value in (product.source_product_code, product.manufacturer_model_code):
        normalized = _normalize_key(value)
        if normalized:
            keys.add(normalized)
    meta = product.source_metadata_raw or {}
    filename_sku = meta.get("filename_sku")
    if isinstance(filename_sku, str) and filename_sku.strip():
        keys.add(_normalize_key(filename_sku))
    return keys


def _is_photo_invented_product(product: Product) -> bool:
    """Товар, похожий на изобретённый из одиночного фото (без SKU каталога)."""
    meta = product.source_metadata_raw or {}
    if meta.get("origin_image_document_id") or meta.get("filename_sku"):
        return True
    code = (product.source_product_code or "").strip()
    if code and _SYNTHETIC_CODE_RE.match(code):
        return True
    if not code and product.manufacturer_model_code:
        # VLM часто пишет model с фото, SKU пустой
        return True
    return False


def _suppress_product(product: Product, *, target: Product, reason: str, matched_stem: str | None) -> None:
    meta = dict(product.source_metadata_raw or {})
    meta["card_suppressed"] = True
    meta["card_suppress_reason"] = reason
    meta["merged_into_product_id"] = str(target.id)
    if matched_stem:
        meta["matched_filename_stem"] = matched_stem
    product.source_metadata_raw = meta


def _resolve_target_for_doc(
    doc: SourceDocument, catalog_index: dict[str, Product]
) -> tuple[Product | None, str | None]:
    """Каталожный товар и совпавший stem имени файла для image-документа."""
    for stem in _stem_sku_candidates(doc.original_filename):
        key = _normalize_key(stem)
        if key and key in catalog_index:
            return catalog_index[key], stem
    return None, None


def _relink_media_to_target(
    product: Product,
    target: Product,
    *,
    result: MediaReconcileResult,
    reason: str,
    matched_stem: str | None,
    filename: str | None,
) -> None:
    """Подавляет photo-товар как не-карточку и фиксирует перенос в результат."""
    _suppress_product(product, target=target, reason=reason, matched_stem=matched_stem)
    result.products_suppressed += 1
    result.details.append(
        {
            "from_product_id": str(product.id),
            "to_product_id": str(target.id),
            "filename": filename,
            "stem": matched_stem,
        }
    )


def _reconcile_photo_products(
    *,
    job_id: UUID,
    products: list[Product],
    documents: dict[UUID, SourceDocument],
    media_by_product: dict[UUID, list[ProductMedia]],
    catalog_index: dict[str, Product],
    result: MediaReconcileResult,
) -> None:
    """Путь A: photo-товары с media → каталог по stem файла."""
    for product in products:
        if not _is_photo_invented_product(product):
            continue
        source_doc = _origin_document_for(product, documents, media_by_product)
        if source_doc is None:
            continue
        mime = (source_doc.detected_mime_type or source_doc.declared_mime_type or "").lower()
        if not mime.startswith("image/"):
            continue
        target, matched_stem = _resolve_target_for_doc(source_doc, catalog_index)
        if target is None or target.id == product.id:
            continue
        for media in media_by_product.get(product.id, []):
            media.product_id = target.id
            result.media_relinked += 1
        _relink_media_to_target(
            product,
            target,
            result=result,
            reason="sku_filename_media_only",
            matched_stem=matched_stem,
            filename=source_doc.original_filename,
        )
        logger.info(
            "media_reconcile_sku_filename",
            job_id=str(job_id),
            from_product_id=str(product.id),
            to_product_id=str(target.id),
            filename=source_doc.original_filename,
        )


def _origin_document_for(
    product: Product,
    documents: dict[UUID, SourceDocument],
    media_by_product: dict[UUID, list[ProductMedia]],
) -> SourceDocument | None:
    """Документ-источник photo-товара (по метаданным или media)."""
    meta = product.source_metadata_raw or {}
    origin_id = meta.get("origin_image_document_id")
    if isinstance(origin_id, str) and origin_id:
        try:
            source_doc = documents.get(UUID(origin_id))
        except ValueError:
            source_doc = None
        if source_doc is not None:
            return source_doc
    for media in media_by_product.get(product.id, []):
        if media.source_document_id and media.source_document_id in documents:
            return documents[media.source_document_id]
    return None


def _suppress_other_products_for_doc(
    doc: SourceDocument,
    *,
    target: Product,
    products: list[Product],
    media_by_product: dict[UUID, list[ProductMedia]],
    matched_stem: str | None,
    result: MediaReconcileResult,
) -> None:
    """Подавляет чужие photo-товары, пришедшие из image-документа с SKU-именем."""
    for product in products:
        if product.id == target.id:
            continue
        meta = product.source_metadata_raw or {}
        origin = str(meta.get("origin_image_document_id") or "")
        from_this_doc = origin == str(doc.id)
        if not from_this_doc:
            from_this_doc = any(m.source_document_id == doc.id for m in media_by_product.get(product.id, []))
        if not from_this_doc or is_card_suppressed(product):
            continue
        _suppress_product(
            product,
            target=target,
            reason="image_filename_sku_overrides_vlm_identity",
            matched_stem=matched_stem,
        )
        result.products_suppressed += 1
        result.details.append(
            {
                "from_product_id": str(product.id),
                "to_product_id": str(target.id),
                "filename": doc.original_filename,
                "stem": matched_stem,
                "path": "document_sku",
            }
        )


def _reconcile_image_documents(
    *,
    products: list[Product],
    documents: dict[UUID, SourceDocument],
    media_by_product: dict[UUID, list[ProductMedia]],
    media_by_document: dict[UUID, list[ProductMedia]],
    catalog_index: dict[str, Product],
    result: MediaReconcileResult,
) -> None:
    """Путь B: image-документ с SKU в имени → media на каталог, даже если VLM создал другой SKU."""
    for doc in documents.values():
        mime = (doc.detected_mime_type or doc.declared_mime_type or "").lower()
        if not mime.startswith("image/"):
            continue
        target, matched_stem = _resolve_target_for_doc(doc, catalog_index)
        if target is None:
            continue
        for media in media_by_document.get(doc.id, []):
            if media.product_id != target.id:
                media.product_id = target.id
                result.media_relinked += 1
        _suppress_other_products_for_doc(
            doc,
            target=target,
            products=products,
            media_by_product=media_by_product,
            matched_stem=matched_stem,
            result=result,
        )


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
    media_by_document: dict[UUID, list[ProductMedia]] = {}
    for media in media_rows:
        if media.product_id is not None:
            media_by_product.setdefault(media.product_id, []).append(media)
        if media.source_document_id is not None:
            media_by_document.setdefault(media.source_document_id, []).append(media)

    catalog_index: dict[str, Product] = {}
    for product in products:
        if _is_photo_invented_product(product) and product.source_price_amount is None:
            continue
        for key in _product_identity_keys(product):
            catalog_index.setdefault(key, product)

    result = MediaReconcileResult()
    _reconcile_photo_products(
        job_id=job_id,
        products=products,
        documents=documents,
        media_by_product=media_by_product,
        catalog_index=catalog_index,
        result=result,
    )
    _reconcile_image_documents(
        products=products,
        documents=documents,
        media_by_product=media_by_product,
        media_by_document=media_by_document,
        catalog_index=catalog_index,
        result=result,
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
        if _is_photo_invented_product(product) and product.source_price_amount is None:
            continue
        if _product_identity_keys(product) & wanted:
            return product
    return None
