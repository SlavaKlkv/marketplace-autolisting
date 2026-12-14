"""Маршруты загрузки, выдачи и удаления фотографий проверяемой карточки."""

from __future__ import annotations

from pathlib import Path
from urllib.parse import quote
from uuid import UUID, uuid4

from botocore.exceptions import ClientError
from fastapi import APIRouter, Depends, Query, Request, Response, status
from pydantic import BaseModel
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.api.v1.cards import mappers
from app.api.v1.cards.schemas import DeleteMediaResponse, MediaOut
from app.api.v1.cards.source_preview import (
    SourcePreviewDataResponse,
    build_source_preview_data,
)
from app.api.v1.stage5_deps import get_media_scanner, get_media_storage
from app.config import Settings, get_settings
from app.deps import get_sync_session
from app.domain.media import ImageMetadataError, extract_image_metadata
from app.errors import AppError, ErrorCategory, UploadErrorCode
from app.models import DocumentPage, Product, ProductCard, ProductMedia, SourceDocument
from app.schemas.enums import ProductEntityRole, ScanStatus
from app.services import card_versioning as versioning
from app.services.clamav import ClamAVScanner, rejection_message_for_scan
from app.services.job_pipeline.matching import _sync_target_cards_media, merge_products
from app.services.mime_sniff import sniff_format
from app.services.s3 import S3StorageService

ALLOWED_IMAGE_FORMATS: frozenset[str] = frozenset({"JPEG", "PNG", "WEBP", "TIFF"})
_FORMAT_EXTENSIONS: dict[str, str] = {
    "JPEG": "jpg",
    "PNG": "png",
    "WEBP": "webp",
    "TIFF": "tiff",
}

router = APIRouter(prefix="/cards", tags=["cards · media"])


class MoveMediaRequest(BaseModel):
    """Целевая карточка для ручного переноса фотографии."""

    target_card_id: UUID


class MergeCardsRequest(BaseModel):
    """Целевая карточка для ручного объединения товаров."""

    target_card_id: UUID


@router.post("/{card_id}/merge")
def merge_card_products(
    card_id: UUID,
    body: MergeCardsRequest,
    session: Session = Depends(get_sync_session),
) -> dict[str, str]:
    """Объединяет две карточки одной задачи и переносит все фотографии."""
    source_card = versioning.get_latest_card(session, card_id)
    target_card = versioning.get_latest_card(session, body.target_card_id)
    if (
        source_card.processing_job_id != target_card.processing_job_id
        or source_card.product_id is None
        or target_card.product_id is None
    ):
        raise _media_not_found()
    source = session.get(Product, source_card.product_id)
    target = session.get(Product, target_card.product_id)
    if source is None or target is None:
        raise _media_not_found()
    merge_products(session, target=target, duplicate=source)
    session.commit()
    return {"card_id": str(target_card.card_id)}


@router.post("/{card_id}/media/{media_id}/move")
def move_card_media(
    card_id: UUID,
    media_id: UUID,
    body: MoveMediaRequest,
    session: Session = Depends(get_sync_session),
) -> dict[str, str]:
    """Переносит фото в другую карточку той же задачи с обновлением главных фото."""
    source_card = versioning.get_latest_card(session, card_id)
    target_card = versioning.get_latest_card(session, body.target_card_id)
    if source_card.processing_job_id != target_card.processing_job_id or target_card.product_id is None:
        raise _media_not_found()
    media = _get_card_media_row(session, source_card, media_id)
    if media.product_id == target_card.product_id:
        return {"card_id": str(target_card.card_id)}
    source_product_id = media.product_id
    media.product_id = target_card.product_id
    session.flush()
    if source_product_id is not None:
        _sync_target_cards_media(session, target_id=source_product_id, duplicate_id=source_product_id)
    _sync_target_cards_media(session, target_id=target_card.product_id, duplicate_id=target_card.product_id)
    session.commit()
    return {"card_id": str(target_card.card_id)}


def _ensure_card_product(session: Session, card: ProductCard) -> UUID:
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


def _is_not_found_error(exc: ClientError) -> bool:
    """Проверяет, является ли ошибка S3 отсутствием объекта."""
    error_code = str(exc.response.get("Error", {}).get("Code") or "")
    status_code = int(exc.response.get("ResponseMetadata", {}).get("HTTPStatusCode") or 0)
    return status_code == 404 or error_code in {"NoSuchKey", "404", "NotFound"}


def _media_not_found() -> AppError:
    return AppError(
        code="MEDIA_NOT_FOUND",
        message="Фотография карточки не найдена.",
        category=ErrorCategory.BUSINESS_VALIDATION,
        http_status=404,
        retryable=False,
    )


def _get_card_media_row(session: Session, card: ProductCard, media_id: UUID) -> ProductMedia:
    """Находит запись `ProductMedia`, принадлежащую товару данной карточки."""
    if card.product_id is None:
        raise _media_not_found()
    row = session.execute(
        select(ProductMedia).where(ProductMedia.id == media_id, ProductMedia.product_id == card.product_id)
    ).scalar_one_or_none()
    if row is None:
        raise _media_not_found()
    return row


@router.post("/{card_id}/media", response_model=MediaOut, status_code=status.HTTP_201_CREATED)
async def upload_card_media(
    card_id: UUID,
    request: Request,
    filename: str = Query(default="photo.jpg", min_length=1, max_length=255),
    session: Session = Depends(get_sync_session),
    settings: Settings = Depends(get_settings),
    storage: S3StorageService = Depends(get_media_storage),
    scanner: ClamAVScanner = Depends(get_media_scanner),
) -> MediaOut:
    """Загружает фотографию карточки, проверяет формат/ClamAV и сохраняет в S3."""
    card = versioning.get_latest_card(session, card_id)
    content = await request.body()
    if not content:
        raise AppError(
            code=UploadErrorCode.INVALID_FILE.value,
            message="Пустой файл недопустим.",
            category=ErrorCategory.UPLOAD_VALIDATION,
            http_status=400,
            retryable=False,
        )
    max_bytes = settings.max_file_size_mib * 1024 * 1024
    if len(content) > max_bytes:
        raise AppError(
            code=UploadErrorCode.FILE_TOO_LARGE.value,
            message="Размер фото превышает допустимый лимит.",
            category=ErrorCategory.UPLOAD_VALIDATION,
            http_status=413,
            retryable=False,
        )

    declared_mime = (request.headers.get("content-type") or "").split(";", 1)[0].strip() or None
    detected_format, detected_mime = sniff_format(content, declared_mime)
    if detected_format not in ALLOWED_IMAGE_FORMATS:
        raise AppError(
            code=UploadErrorCode.UNSUPPORTED_FORMAT.value,
            message="Поддерживаются только изображения: JPEG, PNG, WEBP, TIFF.",
            category=ErrorCategory.UPLOAD_VALIDATION,
            http_status=415,
            retryable=False,
        )

    try:
        meta = extract_image_metadata(content)
    except ImageMetadataError as exc:
        raise AppError(
            code=UploadErrorCode.INVALID_FILE.value,
            message=str(exc),
            category=ErrorCategory.UPLOAD_VALIDATION,
            http_status=400,
            retryable=False,
        ) from exc

    scan_status = scanner.scan_bytes(content)
    if scan_status != ScanStatus.CLEAN:
        raise AppError(
            code=scan_status.value,
            message=rejection_message_for_scan(scan_status),
            category=ErrorCategory.UPLOAD_VALIDATION,
            http_status=422,
            retryable=False,
        )

    product_id = _ensure_card_product(session, card)
    digest = str(meta["content_sha256"])
    existing_duplicate = session.execute(
        select(ProductMedia.id).where(ProductMedia.product_id == product_id, ProductMedia.content_sha256 == digest)
    ).first()

    safe_name = filename.replace("/", "_").replace("\\", "_")
    ext = _FORMAT_EXTENSIONS[detected_format]
    storage_key = f"media/{card.processing_job_id}/{card.card_id}/{uuid4().hex}.{ext}"
    storage.put_object_bytes(
        bucket=settings.s3_storage_bucket,
        key=storage_key,
        data=content,
        content_type=detected_mime,
        metadata={"filename": safe_name},
    )

    media_row = ProductMedia(
        processing_job_id=card.processing_job_id,
        product_id=product_id,
        variant_id=card.variant_id,
        storage_key=storage_key,
        content_sha256=digest,
        mime_type=detected_mime,
        width=int(meta["width"]),
        height=int(meta["height"]),
        is_exact_duplicate=existing_duplicate is not None,
        metadata_json={"original_filename": safe_name, "source": "USER_UPLOAD"},
    )
    session.add(media_row)
    session.flush()

    media_cfg = dict(card.payload.get("media") or {})
    excluded = list(media_cfg.get("excluded") or [])
    primary = media_cfg.get("primary")
    is_primary = False
    if not primary:
        versioning.edit_card(
            session,
            card_id,
            media={"primary": str(media_row.id), "excluded": excluded},
            change_source="USER_MEDIA_UPLOAD",
        )
        is_primary = True

    session.commit()
    return MediaOut(
        id=media_row.id,
        storage_key=media_row.storage_key,
        mime_type=media_row.mime_type,
        width=media_row.width,
        height=media_row.height,
        is_exact_duplicate=media_row.is_exact_duplicate,
        is_primary=is_primary,
        is_excluded=False,
        content_url=f"/api/v1/cards/{card.card_id}/media/{media_row.id}/content",
    )


@router.get("/{card_id}/media/{media_id}/content")
def get_card_media_content(
    card_id: UUID,
    media_id: UUID,
    session: Session = Depends(get_sync_session),
    settings: Settings = Depends(get_settings),
    storage: S3StorageService = Depends(get_media_storage),
) -> Response:
    """Возвращает бинарное содержимое фотографии карточки из S3."""
    card = versioning.get_latest_card(session, card_id)
    media_row = _get_card_media_row(session, card, media_id)

    data: bytes | None = None
    for bucket in (settings.s3_storage_bucket, settings.s3_quarantine_bucket):
        try:
            data = storage.get_object_bytes(bucket=bucket, key=media_row.storage_key)
            break
        except ClientError as exc:
            if not _is_not_found_error(exc):
                raise
    if data is None:
        raise _media_not_found()

    return Response(
        content=data,
        media_type=media_row.mime_type or "application/octet-stream",
        headers={"Cache-Control": "private, max-age=3600"},
    )


@router.get("/{card_id}/sources/{document_id}/preview")
def get_card_source_preview(
    card_id: UUID,
    document_id: UUID,
    page: int | None = Query(default=None, ge=1),
    download: bool = Query(default=False),
    session: Session = Depends(get_sync_session),
    settings: Settings = Depends(get_settings),
    storage: S3StorageService = Depends(get_media_storage),
) -> Response:
    """Возвращает предпросмотр исходного файла или отрендеренной страницы из S3."""
    card = versioning.get_latest_card(session, card_id)
    doc = session.get(SourceDocument, document_id)
    if doc is None or doc.processing_job_id != card.processing_job_id:
        raise _media_not_found()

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

    data: bytes | None = None
    for bucket in (settings.s3_storage_bucket, settings.s3_quarantine_bucket):
        try:
            data = storage.get_object_bytes(bucket=bucket, key=storage_key)
            break
        except ClientError as exc:
            if not _is_not_found_error(exc):
                raise
    if data is None:
        raise _media_not_found()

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


@router.get("/{card_id}/sources/{document_id}/preview-data", response_model=SourcePreviewDataResponse)
def get_card_source_preview_data(
    card_id: UUID,
    document_id: UUID,
    sheet: str | None = Query(default=None),
    row: int | None = Query(default=None, ge=1),
    session: Session = Depends(get_sync_session),
    settings: Settings = Depends(get_settings),
    storage: S3StorageService = Depends(get_media_storage),
) -> SourcePreviewDataResponse:
    """Возвращает структурированный предпросмотр реального исходника из S3 без ИИ."""
    card = versioning.get_latest_card(session, card_id)
    doc = session.get(SourceDocument, document_id)
    if doc is None or doc.processing_job_id != card.processing_job_id:
        raise _media_not_found()

    data: bytes | None = None
    for bucket in (settings.s3_storage_bucket, settings.s3_quarantine_bucket):
        try:
            data = storage.get_object_bytes(bucket=bucket, key=doc.storage_key)
            break
        except ClientError as exc:
            if not _is_not_found_error(exc):
                raise
    if data is None:
        raise AppError(
            code="SOURCE_EXPIRED",
            message="Исходный файл удалён по сроку хранения.",
            category=ErrorCategory.BUSINESS_VALIDATION,
            http_status=410,
            retryable=False,
        )

    raw_name = (doc.original_filename or "source").replace("\\", "/").strip()
    filename = Path(raw_name).name or "source"
    media_type = doc.detected_mime_type or doc.declared_mime_type or "application/octet-stream"
    base_url = f"/api/v1/cards/{card_id}/sources/{document_id}/preview"
    return build_source_preview_data(
        data,
        filename=filename,
        source_format=doc.source_format or "",
        mime_type=media_type,
        media_url=base_url,
        download_url=f"{base_url}?download=true",
        sheet=sheet,
        highlight_row=row,
    )


@router.delete("/{card_id}/media/{media_id}", response_model=DeleteMediaResponse)
def delete_card_media(
    card_id: UUID,
    media_id: UUID,
    session: Session = Depends(get_sync_session),
) -> DeleteMediaResponse:
    """Удаляет фотографию карточки и при необходимости переназначает главное фото."""
    card = versioning.get_latest_card(session, card_id)
    media_row = _get_card_media_row(session, card, media_id)
    product_id = card.product_id
    session.delete(media_row)
    session.flush()

    remaining = list(
        session.execute(
            select(ProductMedia).where(ProductMedia.product_id == product_id).order_by(ProductMedia.created_at)
        ).scalars()
    )

    media_cfg = dict(card.payload.get("media") or {})
    old_excluded = list(media_cfg.get("excluded") or [])
    new_excluded = [item for item in old_excluded if item != str(media_id)]
    old_primary = media_cfg.get("primary")

    if str(old_primary or "") == str(media_id):
        excluded_set = set(new_excluded)
        next_item = next((item for item in remaining if str(item.id) not in excluded_set), None)
        new_primary: str | None = str(next_item.id) if next_item is not None else None
    else:
        new_primary = str(old_primary) if old_primary is not None else None

    latest = card
    if new_primary != old_primary or new_excluded != old_excluded:
        result = versioning.edit_card(
            session,
            card_id,
            media={"primary": new_primary, "excluded": new_excluded},
            change_source="USER_MEDIA_DELETE",
        )
        latest = result.card

    session.commit()
    return DeleteMediaResponse(deleted=True, card=mappers.summary(latest))
