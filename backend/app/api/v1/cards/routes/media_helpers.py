"""Вспомогательные функции для маршрутов медиа и превью источников."""

from __future__ import annotations

import io
from pathlib import Path
from urllib.parse import quote
from uuid import UUID

from botocore.exceptions import ClientError
from fastapi import Response
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.config import Settings
from app.errors import AppError, ErrorCategory
from app.models import DocumentPage, Product, ProductCard, ProductMedia, SourceDocument
from app.schemas.enums import ProductEntityRole
from app.services.s3 import S3StorageService

ALLOWED_IMAGE_FORMATS: frozenset[str] = frozenset({"JPEG", "PNG", "WEBP", "TIFF"})
FORMAT_EXTENSIONS: dict[str, str] = {
    "JPEG": "jpg",
    "PNG": "png",
    "WEBP": "webp",
    "TIFF": "tiff",
}


def ensure_card_product(session: Session, card: ProductCard) -> UUID:
    """Гарантирует наличие `Product` у карточки для привязки загруженных фотографий."""
    if card.product_id is not None:
        return card.product_id
    fields = (card.payload.get("fields") or {}) if isinstance(card.payload, dict) else {}
    raw_title = str(fields.get("title") or "").strip() or None
    product = Product(
        processing_job_id=card.processing_job_id,
        entity_role=ProductEntityRole.STANDALONE_SELLABLE.value,
        title_raw=raw_title,
    )
    session.add(product)
    session.flush()
    session.execute(update(ProductCard).where(ProductCard.card_id == card.card_id).values(product_id=product.id))
    card.product_id = product.id
    return product.id


def is_not_found_error(exc: ClientError) -> bool:
    """Проверяет, является ли ошибка S3 отсутствием объекта."""
    error_code = str(exc.response.get("Error", {}).get("Code") or "")
    status_code = int(exc.response.get("ResponseMetadata", {}).get("HTTPStatusCode") or 0)
    return status_code == 404 or error_code in {"NoSuchKey", "404", "NotFound"}


def media_not_found() -> AppError:
    return AppError(
        code="MEDIA_NOT_FOUND",
        message="Фотография карточки не найдена.",
        category=ErrorCategory.BUSINESS_VALIDATION,
        http_status=404,
        retryable=False,
    )


def get_card_media_row(session: Session, card: ProductCard, media_id: UUID) -> ProductMedia:
    """Находит запись `ProductMedia`, принадлежащую товару данной карточки."""
    if card.product_id is None:
        raise media_not_found()
    row = session.execute(
        select(ProductMedia).where(ProductMedia.id == media_id, ProductMedia.product_id == card.product_id)
    ).scalar_one_or_none()
    if row is None:
        raise media_not_found()
    return row


def get_object_bytes_from_buckets(
    storage: S3StorageService,
    settings: Settings,
    storage_key: str,
) -> bytes | None:
    """Читает объект из storage или quarantine bucket; `None`, если не найден."""
    for bucket in (settings.s3_storage_bucket, settings.s3_quarantine_bucket):
        try:
            return storage.get_object_bytes(bucket=bucket, key=storage_key)
        except ClientError as exc:
            if not is_not_found_error(exc):
                raise
    return None


def assert_card_source_document(session: Session, card: ProductCard, document_id: UUID) -> SourceDocument:
    """Возвращает исходный документ той же задачи или поднимает MEDIA_NOT_FOUND."""
    doc = session.get(SourceDocument, document_id)
    if doc is None or doc.processing_job_id != card.processing_job_id:
        raise media_not_found()
    return doc


def resolve_document_image_index(doc: SourceDocument, index: int) -> int:
    """Проверяет, что для документа запрошен допустимый номер картинки."""
    fmt = (doc.source_format or "").upper()
    if fmt in {"PDF", "TXT", "MD", "CSV", "TSV", "JSON", "XML"} or index < 0:
        raise media_not_found()
    return index


def extract_embedded_image(
    data: bytes,
    *,
    source_format: str,
    mime_type: str,
    index: int,
) -> tuple[bytes, str] | None:
    """Достаёт картинку из байтов документа DOCX/XLSX/PPTX; None, если её нет."""
    from app.api.v1.cards.source_preview import extract_document_image

    fmt = (source_format or "").upper()
    mime = (mime_type or "").lower()
    doc: object | None = None
    workbook = None
    if fmt == "DOCX" or "wordprocessingml" in mime:
        from docx import Document

        doc = Document(io.BytesIO(data))
    elif fmt in {"XLSX", "XLS"} or "spreadsheet" in mime:
        import openpyxl

        workbook = openpyxl.load_workbook(io.BytesIO(data), read_only=False, data_only=True)
        doc = workbook
    elif fmt == "PPTX" or "presentationml" in mime:
        from pptx import Presentation

        doc = Presentation(io.BytesIO(data))
    if doc is None:
        return None
    try:
        return extract_document_image(doc, index)
    finally:
        if workbook is not None:
            workbook.close()


def resolve_source_preview_key(
    session: Session,
    doc: SourceDocument,
    page: int | None,
    *,
    download: bool,
) -> tuple[str, str]:
    """Возвращает storage_key и media_type для превью исходника."""
    storage_key = doc.storage_key
    media_type = doc.detected_mime_type or doc.declared_mime_type or "application/octet-stream"
    if page is not None and not download:
        page_row = session.execute(
            select(DocumentPage).where(
                DocumentPage.source_document_id == doc.id,
                DocumentPage.page_number == page,
            )
        ).scalar_one_or_none()
        if page_row is not None and page_row.rendered_storage_key:
            storage_key = page_row.rendered_storage_key
            media_type = "image/png"
    return storage_key, media_type


def source_preview_response(
    *,
    data: bytes,
    doc: SourceDocument,
    media_type: str,
    download: bool,
) -> Response:
    """Собирает HTTP-ответ превью исходного файла."""
    fmt = (doc.source_format or "").upper()
    if not download and (
        fmt in {"CSV", "TSV", "TXT", "MD"}
        or media_type.lower() in {"text/csv", "application/csv", "text/tab-separated-values"}
    ):
        media_type = "text/plain; charset=utf-8"

    raw_name = (doc.original_filename or "source").replace("\\", "/").strip()
    safe_name = Path(raw_name).name or "source"
    ascii_name = safe_name.encode("ascii", "ignore").decode("ascii").replace('"', "") or "source"
    encoded_name = quote(safe_name, safe="")
    disposition_kind = "attachment" if download else "inline"
    disposition = f"{disposition_kind}; filename=\"{ascii_name}\"; filename*=UTF-8''{encoded_name}"

    return Response(
        content=data,
        media_type=media_type,
        headers={
            "Cache-Control": "private, max-age=3600",
            "Content-Disposition": disposition,
        },
    )


def document_image_response(data: bytes, mime_type: str) -> Response:
    """Собирает HTTP-ответ картинки, извлечённой из документа."""
    return Response(
        content=data,
        media_type=mime_type,
        headers={"Cache-Control": "private, max-age=3600"},
    )


def media_content_response(data: bytes, mime_type: str | None) -> Response:
    """Собирает HTTP-ответ бинарного содержимого фотографии карточки."""
    return Response(
        content=data,
        media_type=mime_type or "application/octet-stream",
        headers={"Cache-Control": "private, max-age=3600"},
    )
