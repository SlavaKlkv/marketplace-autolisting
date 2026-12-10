"""Сервис публикации одобренных карточек в WooCommerce и фиксации результатов в БД."""

from __future__ import annotations

from app.services.marketplace_publishing.draft_builder import build_listing_draft_from_card
from app.services.marketplace_publishing.images import load_card_images
from app.services.marketplace_publishing.schemas import BulkCardPublishResult, CardPublicationResult
from app.services.marketplace_publishing.service import (
    check_card_readiness,
    get_job_publications,
    publish_card,
    publish_cards_bulk,
    refresh_card_publication,
)

__all__ = [
    "BulkCardPublishResult",
    "CardPublicationResult",
    "build_listing_draft_from_card",
    "check_card_readiness",
    "get_job_publications",
    "load_card_images",
    "publish_card",
    "publish_cards_bulk",
    "refresh_card_publication",
]
