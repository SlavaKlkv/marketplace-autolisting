"""Извлечение встроенных фотографий каталогов в галереи товаров."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from hashlib import sha256
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.domain.media import ImageMetadataError, extract_image_metadata
from app.errors import AppError
from app.models import Product, ProductMedia, SourceDocument
from app.parsers.limits import limits_from_settings
from app.parsers.zip_guard import open_safe_zip
from app.services.clarification import create_clarification
from app.services.mime_sniff import sniff_format
from app.services.s3 import S3StorageService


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


def attach_embedded_images(
    session: Session,
    settings: Settings,
    *,
    document: SourceDocument,
    content: bytes | None,
    new_product_ids: list[UUID],
    storage: S3StorageService | None = None,
) -> int:
    """Сохраняет картинки и связывает их только с однозначным товаром."""
    mime_type = document.detected_mime_type or document.declared_mime_type or ""
    if content is None or mime_type not in {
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
    storage_service = storage or S3StorageService(settings)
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
