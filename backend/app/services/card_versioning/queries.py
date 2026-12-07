"""Чтение карточек, локалей и контрактов версии."""

from __future__ import annotations

import copy
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import ProductCard, ProductCardLocale
from app.schemas.domain import ProductCardVersionContract
from app.schemas.enums import ApprovalStatus
from app.services.card_versioning.errors import business_error, stale_approval_error


def to_contract(card: ProductCard) -> ProductCardVersionContract:
    """ORM-карточка → контракт версии (`card_id` + `version` + `fingerprint`)."""
    return ProductCardVersionContract(
        card_id=card.card_id,
        version=card.version,
        fingerprint=card.fingerprint,
        approval_status=ApprovalStatus(card.approval_status),
        payload=dict(card.payload),
    )


def locale_to_dict(row: ProductCardLocale) -> dict[str, Any]:
    """Строка локали → словарь, участвующий в fingerprint."""
    return {
        "locale": row.locale,
        "title": row.title,
        "description": row.description,
        "original_title": row.original_title,
        "original_description": row.original_description,
        "original_language": row.original_language,
        "is_original": row.is_original,
        "fields": copy.deepcopy(row.fields),
    }


def get_latest_card(session: Session, card_id: UUID) -> ProductCard:
    """Актуальная версия карточки либо 404."""
    card = (
        session.execute(
            select(ProductCard)
            .where(ProductCard.card_id == card_id, ProductCard.is_latest.is_(True))
            .order_by(ProductCard.version.desc())
        )
        .scalars()
        .first()
    )
    if card is None:
        raise business_error("CARD_NOT_FOUND", "Карточка не найдена.", 404)
    return card


def get_card_version(session: Session, card_id: UUID, version: int) -> ProductCard:
    """Конкретная версия карточки либо 404."""
    card = session.execute(
        select(ProductCard).where(ProductCard.card_id == card_id, ProductCard.version == version)
    ).scalar_one_or_none()
    if card is None:
        raise business_error("CARD_NOT_FOUND", "Версия карточки не найдена.", 404)
    return card


def list_locales(session: Session, card: ProductCard) -> list[ProductCardLocale]:
    """Локали указанной версии карточки в стабильном порядке."""
    return list(
        session.execute(
            select(ProductCardLocale)
            .where(ProductCardLocale.product_card_id == card.id)
            .order_by(ProductCardLocale.locale)
        ).scalars()
    )


def current_locales(session: Session, card: ProductCard) -> list[dict[str, Any]]:
    """Локали актуальной версии как словари для fingerprint / правок."""
    return [locale_to_dict(row) for row in list_locales(session, card)]


def assert_expected(current: ProductCard, version: int | None, fingerprint: str | None) -> None:
    """Правка/решение на основе устаревшей версии блокируется."""
    if version is not None and version != current.version:
        raise stale_approval_error()
    if fingerprint is not None and fingerprint != current.fingerprint:
        raise stale_approval_error()
