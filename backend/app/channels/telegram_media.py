"""Загрузка изображений для Telegram: уточнения и превью карточек."""

from __future__ import annotations

from uuid import UUID

from botocore.exceptions import ClientError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.models import ProductCard, ProductMedia, SourceDocument, UserClarification
from app.services.s3 import S3StorageService


def _read_media_bytes(
    settings: Settings,
    storage: S3StorageService,
    *,
    storage_key: str,
) -> tuple[bytes, str] | None:
    """Читает объект из storage/quarantine; возвращает (bytes, filename) или None."""
    filename = storage_key.rsplit("/", 1)[-1] or "photo.jpg"
    for bucket in (settings.s3_storage_bucket, settings.s3_quarantine_bucket):
        try:
            data = storage.get_object_bytes(bucket=bucket, key=storage_key)
            if data:
                return data, filename
        except ClientError:
            continue
    return None


def _media_for_clarification(session: Session, item: UserClarification) -> ProductMedia | None:
    """Подбирает ProductMedia для pipeline-уточнения."""
    scope_ids = [str(value) for value in (item.scope_entity_ids or [])]
    if not scope_ids:
        return None
    scope_type = (item.scope_type or "").lower()
    try:
        scope_uuid = UUID(scope_ids[0])
    except ValueError:
        return None
    if scope_type == "media" or item.target_field == "media":
        by_id = session.get(ProductMedia, scope_uuid)
        if by_id is not None:
            return by_id
        return session.execute(
            select(ProductMedia)
            .where(
                ProductMedia.processing_job_id == item.processing_job_id,
                ProductMedia.source_document_id == scope_uuid,
            )
            .order_by(ProductMedia.created_at.asc())
            .limit(1)
        ).scalar_one_or_none()
    if scope_type == "document":
        return session.execute(
            select(ProductMedia)
            .where(
                ProductMedia.processing_job_id == item.processing_job_id,
                ProductMedia.source_document_id == scope_uuid,
            )
            .order_by(ProductMedia.created_at.asc())
            .limit(1)
        ).scalar_one_or_none()
    if item.target_field == "product_merge":
        return session.execute(
            select(ProductMedia)
            .where(
                ProductMedia.processing_job_id == item.processing_job_id,
                ProductMedia.product_id == scope_uuid,
            )
            .order_by(ProductMedia.created_at.asc())
            .limit(1)
        ).scalar_one_or_none()
    return None


def load_clarification_image(
    session: Session,
    settings: Settings,
    item: UserClarification,
    *,
    storage: S3StorageService | None = None,
) -> tuple[bytes, str] | None:
    """Байты спорного изображения для уточнения (media/document/merge)."""
    storage = storage or S3StorageService(settings)
    media = _media_for_clarification(session, item)
    if media is not None:
        loaded = _read_media_bytes(settings, storage, storage_key=media.storage_key)
        if loaded is not None:
            return loaded
    scope_ids = [str(value) for value in (item.scope_entity_ids or [])]
    if not scope_ids:
        return None
    try:
        scope_uuid = UUID(scope_ids[0])
    except ValueError:
        return None
    document = session.get(SourceDocument, scope_uuid)
    if document is None or not document.storage_key:
        return None
    return _read_media_bytes(settings, storage, storage_key=document.storage_key)


def load_card_primary_image(
    session: Session,
    settings: Settings,
    card: ProductCard,
    *,
    storage: S3StorageService | None = None,
) -> tuple[bytes, str] | None:
    """Главное фото карточки: payload.media.primary или первое media товара."""
    storage = storage or S3StorageService(settings)
    payload = card.payload if isinstance(card.payload, dict) else {}
    raw_media = payload.get("media")
    media_cfg: dict[str, object] = raw_media if isinstance(raw_media, dict) else {}
    primary_raw = media_cfg.get("primary")
    media: ProductMedia | None = None
    if primary_raw:
        try:
            media = session.get(ProductMedia, UUID(str(primary_raw)))
        except ValueError:
            media = None
    if media is None and card.product_id is not None:
        media = session.execute(
            select(ProductMedia)
            .where(
                ProductMedia.processing_job_id == card.processing_job_id,
                ProductMedia.product_id == card.product_id,
            )
            .order_by(ProductMedia.created_at.asc())
            .limit(1)
        ).scalar_one_or_none()
    if media is None:
        return None
    return _read_media_bytes(settings, storage, storage_key=media.storage_key)
