"""Подготовка блоков, синтетических строк страниц и сохранение каталога/доказательств в БД."""

from __future__ import annotations

from pathlib import Path
import re
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    DocumentBlock,
    FieldEvidence,
    ProcessingIssue,
    Product,
    ProductComponent,
    ProductMedia,
    ProductVariant,
    SourceDocument,
)
from app.services.clarification import create_clarification


def blocks_as_dicts(blocks: list[DocumentBlock]) -> list[dict[str, Any]]:
    """Преобразует ORM-блоки документа в словари для агентов извлечения."""
    return [
        {
            "block_family": block.block_family,
            "block_type": block.block_type,
            "source_locator": block.source_locator,
            "raw_content": block.raw_content or "",
            "metadata": dict(block.metadata_json or {}),
        }
        for block in blocks
    ]


def catalog_hint_from_filename(filename: str | None) -> tuple[str, str]:
    """Бренд и тематический заголовок из имени файла каталога (без расширения)."""
    stem = Path(filename or "Catalog").stem.strip() or "Catalog"
    # Убираем типичные префиксы вроде «QIXIN-2026 First Quarter …»
    cleaned = " ".join(stem.replace("_", " ").replace("-", " ").split())
    brand = cleaned.split()[0] if cleaned else "Catalog"
    return brand[:80], cleaned[:200]


def _is_generic_upload_filename(filename: str | None) -> bool:
    """True для photo.jpg / IMG_1 и т.п. — из имени нельзя выводить товар."""
    if not filename:
        return True
    stem = Path(filename).stem.strip().lower()
    if not stem:
        return True
    if stem in {"photo", "image", "img", "picture", "pic", "scan", "untitled", "upload", "file"}:
        return True
    return (
        re.fullmatch(
            r"(?:photo|image|img|pic|picture|scan|dsc|telegram|tg|untitled|file|upload)[_\-.]?\d*",
            stem,
        )
        is not None
    )


def should_skip_filename_synthetic(
    *,
    mime_type: str | None,
    blocks: list[dict[str, Any]],
    filename: str | None = None,
) -> bool:
    """Не изобретать товар из служебных имён вроде photo.jpg / IMG_0001.

    Meaningful имена (modern_chair.jpg) по-прежнему могут дать synthetic-заглушку,
    если VLM недоступен. Telegram chat photo всегда приходит как photo.jpg — его
    нельзя превращать в карточку «цифровая фотография JPEG».
    """
    if not _is_generic_upload_filename(filename):
        return False
    mime = (mime_type or "").strip().lower()
    if mime.startswith("image/"):
        return True
    image_only = bool(blocks) and all(block.get("block_type") == "image" for block in blocks)
    return image_only


def blocks_have_readable_text(blocks: list[dict[str, Any]]) -> bool:
    """Есть ли в документе непустой текст, из которого ещё можно собрать товар."""
    for block in blocks:
        if block.get("block_type") == "image":
            continue
        if str(block.get("raw_content") or "").strip():
            return True
    return False


def synthetic_rows_from_pages(
    blocks: list[dict[str, Any]],
    *,
    limit: int,
    filename: str | None = None,
) -> list[dict[str, Any]]:
    """Заглушки только для скана без текста. Одиночные фото с generic-именем пропускаются."""
    brand, catalog_title = catalog_hint_from_filename(filename)
    generic_name = _is_generic_upload_filename(filename)
    rows: list[dict[str, Any]] = []
    for index, block in enumerate(blocks):
        block_type = block.get("block_type")
        text = str(block.get("raw_content") or "").strip()
        is_image = block_type == "image"
        is_empty_page = (block_type == "pdf_page" or block.get("block_family") == "page") and not text
        if not is_image and not is_empty_page:
            continue
        # Не делаем товар «Цифровая фотография JPEG» из Telegram photo.jpg без OCR-текста.
        if is_image and generic_name and not text:
            continue
        meta = block.get("metadata") or {}
        page_no = meta.get("page_number") or (index + 1)
        locator = str(block.get("source_locator") or f"page={page_no}")
        title = next((line.strip() for line in text.splitlines() if line.strip()), "")
        if not title:
            title = catalog_title if is_image else f"{catalog_title} — page {page_no}"
        if text:
            description = text[:2000]
        elif is_image:
            description = f"Source image {filename or 'photo'} ({locator}). Review and enrich before publishing."
        else:
            description = (
                f"Source page {page_no} from {filename or 'catalog'} ({locator}). "
                "Scanned page without text layer — review and enrich before publishing."
            )
        rows.append(
            {
                "title": title[:240],
                "source_product_code": f"IMG{index + 1:04d}" if is_image else f"P{int(page_no):04d}",
                "brand": brand,
                "description": description,
                "category": catalog_title,
            }
        )
        if len(rows) >= limit:
            break
    return rows


def _parse_optional_int(value: Any) -> int | None:
    """Преобразует значение метаданных в int или возвращает None."""
    if value is None or isinstance(value, bool):
        return None
    try:
        return int(value)
    except TypeError, ValueError:
        return None


def _build_source_product_media(
    *,
    job_id: UUID,
    product_id: UUID | None,
    document: SourceDocument,
    mime_type: str,
    width: int | None,
    height: int | None,
) -> ProductMedia:
    """Создаёт запись ProductMedia на основе загруженного исходного изображения."""
    filename = (document.original_filename or "").lower()
    role = "product"
    for pattern, candidate in (
        (r"(?:^|[_\-. ])(?:barcode|ean|штрихкод)(?:[_\-. ]|$)", "barcode"),
        (r"(?:^|[_\-. ])(?:label|tag|этикетка|бирка)(?:[_\-. ]|$)", "label"),
        (r"(?:^|[_\-. ])(?:box|package|упаковка)(?:[_\-. ]|$)", "packaging"),
        (r"(?:^|[_\-. ])(?:detail|closeup|деталь)(?:[_\-. ]|$)", "detail"),
        (r"(?:^|[_\-. ])(?:side|angle|back|сбоку)(?:[_\-. ]|$)", "angle"),
        (r"(?:^|[_\-. ])(?:front|hero|main|главное)(?:[_\-. ]|$)", "hero"),
    ):
        if re.search(pattern, filename):
            role = candidate
            break
    return ProductMedia(
        processing_job_id=job_id,
        product_id=product_id,
        variant_id=None,
        source_document_id=document.id,
        storage_key=document.storage_key,
        content_sha256=document.content_sha256,
        mime_type=mime_type,
        width=width,
        height=height,
        is_exact_duplicate=False,
        metadata_json={"original_filename": document.original_filename, "source": "SOURCE_DOCUMENT", "role": role},
    )


def _attach_media_to_products(
    session: Session,
    *,
    job_id: UUID,
    document: SourceDocument,
    mime_type: str,
    width: int | None,
    height: int | None,
    products: list[Product],
) -> int:
    """Идемпотентно создаёт ProductMedia для указанного списка товаров."""
    if not products:
        return 0
    product_ids = [product.id for product in products]
    existing_pairs = set(
        session.execute(
            select(ProductMedia.product_id, ProductMedia.content_sha256).where(
                ProductMedia.product_id.in_(product_ids),
            )
        ).all()
    )
    created = 0
    for product in products:
        if (product.id, document.content_sha256) in existing_pairs:
            continue
        session.add(
            _build_source_product_media(
                job_id=job_id,
                product_id=product.id,
                document=document,
                mime_type=mime_type,
                width=width,
                height=height,
            )
        )
        created += 1
    if created:
        session.flush()
    return created


def attach_source_image_media(
    session: Session,
    *,
    job_id: UUID,
    document: SourceDocument,
    blocks: list[dict[str, Any]],
    target_product_ids: list[UUID] | None = None,
) -> int:
    """Привязывает фото к распознанным из него товарам или создаёт уточнение при неоднозначности."""
    mime_type = (document.detected_mime_type or document.declared_mime_type or "").strip()
    if not mime_type.lower().startswith("image/"):
        return 0

    image_blocks = [block for block in blocks if block.get("block_type") == "image"]
    if not image_blocks and any(block.get("block_type") == "image_error" for block in blocks):
        return 0

    first_meta = (image_blocks[0].get("metadata") or {}) if image_blocks else {}
    width = _parse_optional_int(first_meta.get("width"))
    height = _parse_optional_int(first_meta.get("height"))

    if target_product_ids:
        target_products = list(
            session.execute(
                select(Product)
                .where(Product.processing_job_id == job_id, Product.id.in_(target_product_ids))
                .order_by(Product.created_at)
            ).scalars()
        )
        return _attach_media_to_products(
            session,
            job_id=job_id,
            document=document,
            mime_type=mime_type,
            width=width,
            height=height,
            products=target_products,
        )

    products = list(
        session.execute(
            select(Product).where(Product.processing_job_id == job_id).order_by(Product.created_at)
        ).scalars()
    )
    if not products:
        return 0

    if len(products) == 1:
        return _attach_media_to_products(
            session,
            job_id=job_id,
            document=document,
            mime_type=mime_type,
            width=width,
            height=height,
            products=products,
        )

    existing_unlinked = session.execute(
        select(ProductMedia.id).where(
            ProductMedia.processing_job_id == job_id,
            ProductMedia.product_id.is_(None),
            ProductMedia.source_document_id == document.id,
            ProductMedia.content_sha256 == document.content_sha256,
        )
    ).first()
    if existing_unlinked is None:
        session.add(
            _build_source_product_media(
                job_id=job_id,
                product_id=None,
                document=document,
                mime_type=mime_type,
                width=width,
                height=height,
            )
        )

    create_clarification(
        session,
        processing_job_id=job_id,
        question_id=f"media-assign:{document.id}",
        scope_type="document",
        scope_entity_ids=[str(document.id)],
        target_field="media",
        reason="AMBIGUOUS_MEDIA_ASSOCIATION",
        question_text=f"К какому товару привязать изображение «{document.original_filename}»?",
        question_params={"filename": document.original_filename},
        is_blocking=False,
        answer_options=[
            {
                "product_id": str(product.id),
                "label": product.title_raw
                or product.title_normalized
                or product.source_product_code
                or str(product.id),
            }
            for product in products
        ],
    )
    session.flush()
    return 0


def persist_evidence(
    session: Session,
    *,
    job_id: UUID,
    document_id: UUID,
    stage_run_id: UUID,
    agent_result: Any,
) -> int:
    """Сохраняет извлечённые FieldEvidence и найденные проблемы этапа в БД."""
    count = 0
    for item in agent_result.evidence:
        session.add(
            FieldEvidence(
                id=item.id,
                processing_job_id=job_id,
                source_document_id=document_id,
                processing_stage_run_id=stage_run_id,
                target_field=item.target_field,
                association_status=item.association_status.value
                if hasattr(item.association_status, "value")
                else str(item.association_status),
                source_type=item.source_type.value if hasattr(item.source_type, "value") else str(item.source_type),
                raw_value=item.raw_value,
                normalized_candidate=item.normalized_candidate,
                source_locator=agent_result.evidence_locators.get(str(item.id)),
                extraction_route=item.extraction_route.value
                if hasattr(item.extraction_route, "value")
                else str(item.extraction_route),
            )
        )
        count += 1
    for issue in agent_result.issues:
        session.add(
            ProcessingIssue(
                processing_job_id=job_id,
                source_document_id=document_id,
                stage_run_id=stage_run_id,
                scope_type="document",
                severity="WARNING",
                code=str(issue.get("type") or "EXTRACT_ISSUE"),
                message=str(issue)[:1000],
                retryable=True,
                details=dict(issue),
            )
        )
    session.flush()
    return count


def _merge_duplicate_variant(existing: ProductVariant, contract: Any) -> None:
    """Дополняет уже созданный вариант недостающими полями из дубля контракта."""
    if not existing.title_raw and contract.title_raw:
        existing.title_raw = contract.title_raw
    if not existing.gtin and contract.gtin:
        existing.gtin = contract.gtin
    if existing.source_price_amount is None and contract.source_price_amount is not None:
        existing.source_price_amount = contract.source_price_amount
        existing.source_price_currency = contract.source_price_currency
    merged_attrs = dict(existing.attributes or {})
    for attr_key, attr_val in (contract.attributes or {}).items():
        if attr_key not in merged_attrs:
            merged_attrs[attr_key] = attr_val
    existing.attributes = merged_attrs


def persist_catalog(session: Session, *, structured: Any) -> tuple[int, int]:
    """Сохраняет структурированные товары, варианты и связи компонентов в БД."""
    products = 0
    variants = 0
    for contract in structured.products:
        session.add(
            Product(
                id=contract.id,
                processing_job_id=contract.processing_job_id,
                entity_role=contract.entity_role.value
                if hasattr(contract.entity_role, "value")
                else str(contract.entity_role),
                manufacturer_model_code=contract.manufacturer_model_code,
                brand_name=contract.brand_name,
                manufacturer_name=contract.manufacturer_name,
                title_raw=contract.title_raw,
                title_normalized=contract.title_normalized,
                source_product_code=contract.source_product_code,
                gtin=contract.gtin,
                source_price_amount=contract.source_price_amount,
                source_price_currency=contract.source_price_currency,
                attributes=dict(contract.attributes or {}),
                source_metadata_raw=dict(contract.source_metadata_raw or {}),
            )
        )
        products += 1
    seen_variants: dict[tuple[Any, str], ProductVariant] = {}
    for contract in structured.variants:
        sku_key = (
            (contract.product_id, contract.source_product_code) if contract.source_product_code is not None else None
        )
        if sku_key is not None and sku_key in seen_variants:
            _merge_duplicate_variant(seen_variants[sku_key], contract)
            continue

        variant = ProductVariant(
            id=contract.id,
            product_id=contract.product_id,
            source_product_code=contract.source_product_code,
            gtin=contract.gtin,
            title_raw=contract.title_raw,
            source_price_amount=contract.source_price_amount,
            source_price_currency=contract.source_price_currency,
            price_qualifier=contract.price_qualifier,
            price_basis=contract.price_basis,
            attributes=dict(contract.attributes or {}),
            source_metadata_raw={},
        )
        if sku_key is not None:
            seen_variants[sku_key] = variant
        session.add(variant)
        variants += 1
    for contract in structured.components:
        session.add(
            ProductComponent(
                id=contract.id,
                parent_product_id=contract.parent_product_id,
                component_product_id=contract.component_product_id,
                component_variant_id=contract.component_variant_id,
                relation_type=contract.relation_type,
                quantity=contract.quantity,
            )
        )
    session.flush()
    return products, variants
