"""Сервис публикации одобренных карточек в eBay Sandbox и фиксации результатов в БД."""

from __future__ import annotations

from app.services.ebay_publishing.draft_builder import build_listing_draft_from_card
from app.services.ebay_publishing.schemas import (
    BulkCardPublishResult,
    CardPublicationResult,
    build_sandbox_listing_url,
)
from app.services.ebay_publishing.service import (
    check_card_readiness,
    get_job_publications,
    publish_card_to_ebay,
    publish_cards_bulk,
    refresh_card_publication,
)

__all__ = [
    "BulkCardPublishResult",
    "CardPublicationResult",
    "build_listing_draft_from_card",
    "build_sandbox_listing_url",
    "check_card_readiness",
    "get_job_publications",
    "publish_card_to_ebay",
    "publish_cards_bulk",
    "refresh_card_publication",
]
