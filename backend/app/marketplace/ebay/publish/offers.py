"""Общий цикл find → create/update → fees → publish для Offer."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.marketplace.base import ListingDraft, MarketplaceApiError
from app.marketplace.ebay.inventory import InventoryApi, build_offer_payload, format_price
from app.marketplace.ebay.publish.state import PublishState
from app.marketplace.ebay.rate_limit import OperationReservation


@dataclass(slots=True)
class OfferSync:
    offer_id: str
    status: str
    listing_id: str | None
    created: bool


def sync_offer(
    inventory: InventoryApi,
    draft: ListingDraft,
    *,
    sku: str,
    price: Any,
    quantity: int,
    language: str,
    reservation: OperationReservation,
) -> OfferSync:
    """Идемпотентно создаёт или обновляет offer для SKU."""
    offer_payload = build_offer_payload(draft, sku=sku, price=format_price(price), quantity=quantity)
    existing = next(iter(inventory.find_offers(sku, draft.marketplace_id, reservation=reservation)), None)
    if existing is None:
        offer_id = inventory.create_offer(offer_payload, language=language, reservation=reservation)
        return OfferSync(offer_id, "UNPUBLISHED", None, True)
    inventory.update_offer(existing.offer_id, offer_payload, language=language, reservation=reservation)
    return OfferSync(existing.offer_id, existing.status, existing.listing_id, False)


def fetch_listing_fees(
    inventory: InventoryApi,
    offer_ids: list[str],
    state: PublishState,
    reservation: OperationReservation,
) -> None:
    state.stage = "fees"
    try:
        state.fees = inventory.get_listing_fees(offer_ids, reservation=reservation)
    except MarketplaceApiError as exc:
        state.warnings.append(f"getListingFees недоступен: HTTP {exc.status_code}")
