"""Создание и смена версий карточки (PENDING + журнал изменений)."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.domain.card_fingerprint import card_fingerprint, to_jsonable
from app.models import ProductCard, ProductCardChange, ProductCardLocale
from app.schemas.domain import ProductCardVersionContract
from app.schemas.enums import ApprovalStatus
from app.services.card_versioning.workflow import refresh_job_review_status

MAX_CARD_VERSION_HISTORY = 20


def prune_old_versions(
    session: Session,
    card_id: UUID,
    *,
    max_versions: int = MAX_CARD_VERSION_HISTORY,
) -> int:
    """Удаляет самые старые версии карточки сверх лимита, сохраняя актуальную."""
    if max_versions < 1:
        return 0
    cards = list(
        session.execute(
            select(ProductCard).where(ProductCard.card_id == card_id).order_by(ProductCard.version.desc())
        ).scalars()
    )
    if len(cards) <= max_versions:
        return 0
    stale = [card for card in cards[max_versions:] if not card.is_latest]
    if not stale:
        return 0
    stale_ids = [card.id for card in stale]
    cutoff_version = max(card.version for card in stale)
    session.execute(delete(ProductCardLocale).where(ProductCardLocale.product_card_id.in_(stale_ids)))
    session.execute(delete(ProductCard).where(ProductCard.id.in_(stale_ids)))
    session.execute(
        delete(ProductCardChange).where(
            ProductCardChange.card_id == card_id,
            ProductCardChange.to_version <= cutoff_version,
        )
    )
    session.flush()
    return len(stale)


def apply_payload_columns(card: ProductCard, payload: dict[str, Any]) -> None:
    """Синхронизирует денормализованные колонки карточки с payload."""
    category = payload.get("category") or {}
    card.category_code = category.get("code")
    card.category_path = category.get("path")


def add_locales(session: Session, card: ProductCard, locales: list[dict[str, Any]]) -> None:
    """Пишет локали версии и делает flush."""
    for item in locales:
        session.add(
            ProductCardLocale(
                product_card_id=card.id,
                locale=item["locale"],
                title=item.get("title"),
                description=item.get("description"),
                original_title=item.get("original_title"),
                original_description=item.get("original_description"),
                original_language=item.get("original_language"),
                is_original=bool(item.get("is_original")),
                fields=item.get("fields") or {},
            )
        )
    session.flush()


def create_card(
    session: Session,
    *,
    processing_job_id: UUID,
    contract: ProductCardVersionContract,
    locales: list[dict[str, Any]] | None = None,
    product_id: UUID | None = None,
    variant_id: UUID | None = None,
    change_source: str = "GENERATION",
) -> ProductCard:
    """Сохраняет первую версию карточки со статусом PENDING и локалями; fingerprint пересчитывается."""
    payload = to_jsonable(contract.payload)
    locale_dicts = locales or []
    card = ProductCard(
        card_id=contract.card_id,
        version=1,
        fingerprint=card_fingerprint(payload, locale_dicts),
        processing_job_id=processing_job_id,
        product_id=product_id,
        variant_id=variant_id,
        approval_status=ApprovalStatus.PENDING.value,
        payload=payload,
        is_latest=True,
    )
    apply_payload_columns(card, payload)
    session.add(card)
    session.flush()
    add_locales(session, card, locale_dicts)
    session.add(
        ProductCardChange(
            processing_job_id=processing_job_id,
            card_id=card.card_id,
            from_version=None,
            to_version=1,
            from_fingerprint=None,
            to_fingerprint=card.fingerprint,
            change_source=change_source,
            change_payload={},
        )
    )
    session.flush()
    return card


def spawn_version(
    session: Session,
    current: ProductCard,
    *,
    payload: dict[str, Any],
    locales: list[dict[str, Any]],
    change_source: str,
    change_payload: dict[str, Any],
) -> ProductCard:
    """Создаёт новую PENDING-версию; предыдущая перестаёт быть актуальной."""
    new_payload = to_jsonable(payload)
    new = ProductCard(
        card_id=current.card_id,
        version=current.version + 1,
        fingerprint=card_fingerprint(new_payload, locales),
        processing_job_id=current.processing_job_id,
        product_id=current.product_id,
        variant_id=current.variant_id,
        approval_status=ApprovalStatus.PENDING.value,
        publication_status=current.publication_status,
        price_submission_status=current.price_submission_status,
        moderation_status=current.moderation_status,
        source_catalog_direction=current.source_catalog_direction,
        source_catalog_subgroup=current.source_catalog_subgroup,
        assortment_price_segment=current.assortment_price_segment,
        payload=new_payload,
        source_metadata_raw=dict(current.source_metadata_raw),
        is_latest=True,
    )
    apply_payload_columns(new, new_payload)
    current.is_latest = False
    session.add(new)
    session.flush()
    add_locales(session, new, locales)
    session.add(
        ProductCardChange(
            processing_job_id=current.processing_job_id,
            card_id=current.card_id,
            from_version=current.version,
            to_version=new.version,
            from_fingerprint=current.fingerprint,
            to_fingerprint=new.fingerprint,
            change_source=change_source,
            change_payload=to_jsonable(change_payload),
        )
    )
    session.flush()
    prune_old_versions(session, current.card_id)
    refresh_job_review_status(session, current.processing_job_id)
    return new
