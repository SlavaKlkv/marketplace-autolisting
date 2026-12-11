"""Загрузка бинарных изображений карточки из S3 для передачи в WooCommerce Media API."""

from __future__ import annotations

from botocore.exceptions import ClientError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.marketplace.base import ImageBlob
from app.models import ProductCard, ProductMedia
from app.services.s3 import S3StorageService

_MIME_EXTENSIONS: dict[str, str] = {
    "image/jpeg": "jpg",
    "image/jpg": "jpg",
    "image/png": "png",
    "image/webp": "webp",
    "image/tiff": "tiff",
}


def load_card_images(
    session: Session,
    card: ProductCard,
    settings: Settings,
    *,
    storage: S3StorageService | None = None,
) -> list[ImageBlob]:
    """Возвращает бинарные фото карточки (primary первым, исключённые пропущены)."""
    if card.product_id is None:
        return []

    media_cfg = card.payload.get("media") if isinstance(card.payload, dict) else None
    excluded = set((media_cfg or {}).get("excluded") or []) if isinstance(media_cfg, dict) else set()
    primary = str((media_cfg or {}).get("primary") or "") if isinstance(media_cfg, dict) else ""

    rows = list(
        session.execute(
            select(ProductMedia).where(ProductMedia.product_id == card.product_id).order_by(ProductMedia.created_at)
        ).scalars()
    )
    active = [row for row in rows if str(row.id) not in excluded]
    if not active:
        return []
    active.sort(key=lambda row: 0 if str(row.id) == primary else 1)

    s3 = storage or S3StorageService(settings)
    blobs: list[ImageBlob] = []
    for index, row in enumerate(active, start=1):
        data: bytes | None = None
        for bucket in (settings.s3_storage_bucket, settings.s3_quarantine_bucket):
            try:
                data = s3.get_object_bytes(bucket=bucket, key=row.storage_key)
                break
            except ClientError:
                continue
        if data is None:
            continue
        mime = (row.mime_type or "image/jpeg").lower()
        ext = _MIME_EXTENSIONS.get(mime, "jpg")
        blobs.append(
            ImageBlob(
                filename=f"card-{card.card_id}-{index}.{ext}",
                content=data,
                mime_type=mime,
            )
        )
    return blobs
