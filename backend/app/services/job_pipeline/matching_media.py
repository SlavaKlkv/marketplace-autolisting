"""Выбор главного медиа и синхронизация карточек после слияния."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import ProductCard, ProductMedia
from app.services.job_pipeline.matching_constants import MEDIA_ROLE_PRIORITY
from app.services.job_pipeline.media_gallery import gallery_visible_media


def _media_sort_key(row: ProductMedia) -> tuple[int, int, int, Any]:
    """Ключ сортировки для выбора лучшего главного фото (больше — лучше, кроме created_at)."""
    not_dup = 0 if row.is_exact_duplicate else 1
    meta = row.metadata_json if isinstance(row.metadata_json, dict) else {}
    raw_role = str(meta.get("role") or meta.get("photo_role") or "").strip().lower()
    role_rank = MEDIA_ROLE_PRIORITY.get(raw_role, 3 if not raw_role else 2)
    area = int(row.width or 0) * int(row.height or 0)
    return (not_dup, role_rank, area, row.created_at)


def choose_primary_media_id(media_rows: list[ProductMedia]) -> UUID | None:
    """Выбирает лучшее фото товара: не дубликат, приоритет роли hero/angle, максимальное разрешение."""
    candidates = gallery_visible_media(media_rows)
    if not candidates:
        return None
    best = max(candidates, key=lambda row: _media_sort_key(row)[:3])
    return best.id


def _sync_target_cards_media(session: Session, *, target_id: UUID, duplicate_id: UUID) -> None:
    """Синхронизирует карточки после слияния товаров и обновляет primary-медиа."""
    target_cards = list(
        session.execute(
            select(ProductCard).where(ProductCard.product_id == target_id, ProductCard.is_latest.is_(True))
        ).scalars()
    )
    duplicate_cards = (
        list(session.execute(select(ProductCard).where(ProductCard.product_id == duplicate_id)).scalars())
        if duplicate_id != target_id
        else []
    )
    if not target_cards and duplicate_cards:
        for card in duplicate_cards:
            card.product_id = target_id
        target_cards = [card for card in duplicate_cards if card.is_latest]
    elif target_cards and duplicate_cards:
        for card in duplicate_cards:
            card.is_latest = False
            card.product_id = target_id

    if not target_cards:
        return
    media_rows = list(
        session.execute(
            select(ProductMedia).where(ProductMedia.product_id == target_id).order_by(ProductMedia.created_at)
        ).scalars()
    )
    primary_id = choose_primary_media_id(media_rows)
    from app.services.card_versioning.queries import list_locales, locale_to_dict
    from app.services.card_versioning.versions import spawn_version

    for card in target_cards:
        payload = dict(card.payload or {})
        media_cfg = dict(payload.get("media") or {})
        excluded = list(media_cfg.get("excluded") or [])
        new_primary = str(primary_id) if primary_id is not None else None
        updated_media = {**media_cfg, "primary": new_primary, "excluded": excluded}
        if media_cfg.get("primary") == new_primary:
            continue
        payload["media"] = updated_media
        spawn_version(
            session,
            card,
            payload=payload,
            locales=[locale_to_dict(row) for row in list_locales(session, card)],
            change_source="MEDIA_MATCH",
            change_payload={"primary_media_id": new_primary},
        )
