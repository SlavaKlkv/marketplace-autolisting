"""Извлечение встроенных фотографий каталогов в галереи товаров."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from hashlib import sha256
import re
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.domain.media import ImageMetadataError, extract_image_metadata
from app.errors import AppError
from app.models import Product, ProductMedia, ProductVariant, SourceDocument
from app.parsers.limits import limits_from_settings
from app.parsers.zip_guard import open_safe_zip
from app.providers.vlm import iter_pdf_pages_jpeg
from app.services.clarification import create_clarification
from app.services.job_pipeline.image_segmentation import (
    crop_image_region,
    crop_is_card_ready,
    looks_like_text_crop,
    match_region_to_products,
    pad_to_card_aspect,
    trim_text_margins,
)
from app.services.job_pipeline.media_gallery import suppress_pipeline_archive_media
from app.services.mime_sniff import sniff_format
from app.services.s3 import S3StorageService

_PAGE_LOCATOR_RE = re.compile(r"page=(\d+)")


@dataclass(frozen=True, slots=True)
class EmbeddedImage:
    """Исходное изображение с номером страницы или слайда, если он известен."""

    data: bytes
    locator: str
    page_number: int | None


def iter_embedded_images(content: bytes, mime_type: str, settings: Settings) -> Iterator[EmbeddedImage]:
    """Потоково выдаёт картинки PDF, DOCX и PPTX с лимитом количества."""
    if mime_type == "application/pdf":
        import pymupdf

        with pymupdf.open(stream=content, filetype="pdf") as pdf:
            count = 0
            for page_index in range(min(pdf.page_count, settings.max_pdf_pages)):
                for image_index, image_info in enumerate(pdf[page_index].get_images(full=True)):
                    if count >= 200:
                        return
                    xref = int(image_info[0])
                    data = pdf.extract_image(xref).get("image", b"")
                    if data:
                        yield EmbeddedImage(data, f"page={page_index + 1}:image={image_index}", page_index + 1)
                        count += 1
    elif mime_type in {
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    }:
        prefix = "word/media/" if "wordprocessingml" in mime_type else "ppt/media/"
        with open_safe_zip(content, limits_from_settings(settings)) as archive:
            for name in sorted(name for name in archive.namelist() if name.startswith(prefix))[:200]:
                yield EmbeddedImage(archive.read(name), name, None)


def _extract_page_number(locator: str) -> int | None:
    match = _PAGE_LOCATOR_RE.search(locator)
    return int(match.group(1)) if match else None


def _attach_segmented_regions(
    session: Session,
    settings: Settings,
    *,
    document: SourceDocument,
    content: bytes,
    mime_type: str,
    vlm_image_regions: dict[str, list[dict[str, Any]]],
    storage_service: S3StorageService,
) -> int:
    """Вырезает регионы VLM (`box_2d`) и привязывает их ко всем товарам задачи."""
    all_products = list(
        session.execute(select(Product).where(Product.processing_job_id == document.processing_job_id)).scalars()
    )
    if not all_products:
        return 0

    variants_by_product: dict[UUID, list[ProductVariant]] = {}
    for variant in session.execute(
        select(ProductVariant).where(ProductVariant.product_id.in_([p.id for p in all_products]))
    ).scalars():
        variants_by_product.setdefault(variant.product_id, []).append(variant)

    # Image-документ (коллаж ракурсов): товары, распознанные из этого же файла,
    # получают его кропы, даже если в задаче есть другие товары без кодов.
    doc_product_ids: list[UUID] | None = None
    if not mime_type.startswith("application/pdf"):
        doc_id_str = str(document.id)
        doc_product_ids = [
            product.id
            for product in all_products
            if str((product.source_metadata_raw or {}).get("origin_image_document_id") or "") == doc_id_str
        ] or None

    page_bytes_map: dict[int, bytes] = {}
    if mime_type == "application/pdf":
        needed_pages = sorted(
            {
                page_no
                for locator, regions in vlm_image_regions.items()
                if regions and (page_no := _extract_page_number(locator)) is not None
            }
        )
        if needed_pages:
            for page_no, rendered in iter_pdf_pages_jpeg(content, page_numbers=needed_pages):
                if rendered:
                    page_bytes_map[page_no] = rendered

    count = 0
    for locator, regions in vlm_image_regions.items():
        if not regions:
            continue
        if mime_type == "application/pdf":
            page_no = _extract_page_number(locator)
            source_bytes = page_bytes_map.get(page_no) if page_no is not None else None
        else:
            source_bytes = content
        if not source_bytes:
            continue

        for region_idx, region in enumerate(regions):
            role = str(region.get("role") or "main").strip().lower()
            if role == "noise":
                continue
            box_2d = region.get("box_2d")
            if not isinstance(box_2d, list):
                continue
            cropped = crop_image_region(source_bytes, box_2d)
            if cropped is None:
                continue
            # Коллаж: VLM может захватить поля/подписи рядом с фото — ужимаем до фото.
            # На студийном (однотонном) фоне поля — часть композиции карточки 3:4:
            # обрезав их плотно по товару, получаем «определённый» фон с торцами
            # по краю, поэтому такой кроп не ужимаем.
            if not crop_is_card_ready(cropped):
                trimmed = trim_text_margins(cropped)
                if trimmed is not None:
                    cropped = trimmed
            # VLM иногда кадрирует текстовую колонку/коллаж вместо фото — такой кроп
            # нельзя ставить в галерею, даже если промпт просил отделить текст.
            if looks_like_text_crop(cropped):
                continue
            # Карточка показывает фото в портрете 3:4: кроп на однотонном фоне
            # доводим до 3:4, чтобы товар не упирался в края зоны.
            padded = pad_to_card_aspect(cropped)
            if padded is not None:
                cropped = padded
            try:
                fmt, image_mime = sniff_format(cropped, None)
                meta = extract_image_metadata(cropped)
            except AppError, ImageMetadataError, ValueError:
                continue

            digest = sha256(cropped).hexdigest()
            key = f"media/{document.processing_job_id}/{document.id}/segmented/{digest}.{fmt.lower()}"
            storage_service.put_object_bytes(
                bucket=settings.s3_storage_bucket,
                key=key,
                data=cropped,
                content_type=image_mime,
            )

            match_result = match_region_to_products(
                region, all_products, variants_by_product, preferred_product_ids=doc_product_ids
            )
            base_meta: dict[str, Any] = {
                "source": "VLM_SEGMENTED_CROP",
                "locator": f"{locator}:region={region_idx}",
                "role": role,
                "box_2d": box_2d,
                "confidence": region.get("confidence", 0.5),
            }
            if region.get("visual_summary"):
                base_meta["visual_summary"] = region["visual_summary"]
            if region.get("variant_hint"):
                base_meta["variant_hint"] = region["variant_hint"]

            if not match_result.needs_clarification and match_result.product_ids:
                for prod_id in match_result.product_ids:
                    existing = session.execute(
                        select(ProductMedia.id).where(
                            ProductMedia.source_document_id == document.id,
                            ProductMedia.content_sha256 == digest,
                            ProductMedia.product_id == prod_id,
                        )
                    ).first()
                    if existing is not None:
                        continue
                    session.add(
                        ProductMedia(
                            processing_job_id=document.processing_job_id,
                            product_id=prod_id,
                            variant_id=match_result.variant_ids.get(prod_id),
                            source_document_id=document.id,
                            storage_key=key,
                            content_sha256=digest,
                            mime_type=image_mime,
                            width=int(meta["width"]),
                            height=int(meta["height"]),
                            metadata_json=dict(base_meta),
                        )
                    )
                    count += 1
                session.flush()
            else:
                existing = session.execute(
                    select(ProductMedia.id).where(
                        ProductMedia.source_document_id == document.id,
                        ProductMedia.content_sha256 == digest,
                        ProductMedia.product_id.is_(None),
                    )
                ).first()
                if existing is not None:
                    continue
                media = ProductMedia(
                    processing_job_id=document.processing_job_id,
                    product_id=None,
                    source_document_id=document.id,
                    storage_key=key,
                    content_sha256=digest,
                    mime_type=image_mime,
                    width=int(meta["width"]),
                    height=int(meta["height"]),
                    metadata_json=dict(base_meta),
                )
                session.add(media)
                session.flush()
                count += 1
                summary = str(region.get("visual_summary") or "").strip()
                question_text = (
                    f"К какому товару относится это изображение ({summary})?"
                    if summary
                    else "К какому товару относится это изображение из каталога?"
                )
                options: list[dict[str, str]] = [
                    {"product_id": str(item.id), "label": item.title_raw or item.source_product_code or str(item.id)}
                    for item in all_products
                ]
                options.append({"action": "skip", "label": "Не товар / пропустить"})
                create_clarification(
                    session,
                    processing_job_id=document.processing_job_id,
                    question_id=f"media-assign:{media.id}",
                    scope_type="media",
                    scope_entity_ids=[str(media.id)],
                    target_field="media",
                    reason="AMBIGUOUS_MEDIA_ASSOCIATION",
                    question_text=question_text,
                    is_blocking=False,
                    answer_options=options,
                )
    return count


def attach_embedded_images(
    session: Session,
    settings: Settings,
    *,
    document: SourceDocument,
    content: bytes | None,
    new_product_ids: list[UUID],
    storage: S3StorageService | None = None,
    vlm_image_regions: dict[str, list[dict[str, Any]]] | None = None,
) -> int:
    """Сохраняет картинки и связывает их с товарами (через VLM-сегментацию или fallback)."""
    mime_type = document.detected_mime_type or document.declared_mime_type or ""
    if content is None:
        return 0
    storage_service = storage or S3StorageService(settings)
    if vlm_image_regions and any(vlm_image_regions.values()):
        segmented_count = _attach_segmented_regions(
            session,
            settings,
            document=document,
            content=content,
            mime_type=mime_type,
            vlm_image_regions=vlm_image_regions,
            storage_service=storage_service,
        )
        if segmented_count > 0:
            # Quarantine SOURCE_DOCUMENT — служебный архив, не второе товарное фото.
            suppress_pipeline_archive_media(
                session,
                document_id=document.id,
                product_ids=new_product_ids or None,
            )
            session.flush()
            return segmented_count
    if mime_type not in {
        "application/pdf",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    }:
        return 0
    products = list(
        session.execute(
            select(Product).where(
                Product.processing_job_id == document.processing_job_id,
                Product.id.in_(new_product_ids),
            )
        ).scalars()
    )
    if not products:
        return 0
    by_page = {
        int(product.source_product_code[1:]): product
        for product in products
        if product.source_product_code
        and product.source_product_code.startswith("P")
        and product.source_product_code[1:].isdigit()
    }
    count = 0
    for image in iter_embedded_images(content, mime_type, settings):
        if len(image.data) > settings.max_file_size_mib * 1024 * 1024:
            continue
        try:
            fmt, image_mime = sniff_format(image.data, None)
            if fmt not in {"JPEG", "PNG", "WEBP", "TIFF"}:
                continue
            meta = extract_image_metadata(image.data)
        except AppError, ImageMetadataError, ValueError:
            continue
        digest = sha256(image.data).hexdigest()
        product = by_page.get(image.page_number) if image.page_number is not None else None
        if product is None and len(products) == 1:
            product = products[0]
        existing = session.execute(
            select(ProductMedia.id).where(
                ProductMedia.source_document_id == document.id,
                ProductMedia.content_sha256 == digest,
                ProductMedia.product_id == (product.id if product else None),
            )
        ).first()
        if existing is not None:
            continue
        key = f"media/{document.processing_job_id}/{document.id}/embedded/{digest}.{fmt.lower()}"
        storage_service.put_object_bytes(
            bucket=settings.s3_storage_bucket,
            key=key,
            data=image.data,
            content_type=image_mime,
        )
        media = ProductMedia(
            processing_job_id=document.processing_job_id,
            product_id=product.id if product else None,
            source_document_id=document.id,
            storage_key=key,
            content_sha256=digest,
            mime_type=image_mime,
            width=int(meta["width"]),
            height=int(meta["height"]),
            metadata_json={"source": "EMBEDDED_IMAGE", "locator": image.locator, "role": "product"},
        )
        session.add(media)
        session.flush()
        count += 1
        if product is None:
            create_clarification(
                session,
                processing_job_id=document.processing_job_id,
                question_id=f"media-assign:{media.id}",
                scope_type="media",
                scope_entity_ids=[str(media.id)],
                target_field="media",
                reason="AMBIGUOUS_MEDIA_ASSOCIATION",
                question_text="К какому товару относится это изображение из каталога?",
                is_blocking=False,
                answer_options=[
                    {"product_id": str(item.id), "label": item.title_raw or item.source_product_code or str(item.id)}
                    for item in products
                ],
            )
    return count
