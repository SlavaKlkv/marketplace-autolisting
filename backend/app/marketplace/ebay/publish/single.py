from __future__ import annotations

from typing import Any

from app.marketplace.base import ListingDraft, PublishResult, SkuOutcome
from app.marketplace.ebay.inventory import InventoryApi, build_inventory_item_payload
from app.marketplace.ebay.publish.offers import fetch_listing_fees, sync_offer
from app.marketplace.ebay.publish.readback import compare_item, compare_offer
from app.marketplace.ebay.publish.results import finish_success, finish_with_mismatches
from app.marketplace.ebay.publish.state import PublishState
from app.marketplace.ebay.rate_limit import OperationReservation


def verify_single(
    inventory: InventoryApi,
    draft: ListingDraft,
    state: PublishState,
    reservation: OperationReservation,
) -> list[str]:
    mismatches: list[str] = []
    sku = draft.sku
    offer = inventory.get_offer(state.offer_ids[sku], reservation=reservation)
    item = inventory.get_inventory_item(sku, reservation=reservation)
    mismatches.extend(
        compare_offer(
            offer, listing_id=state.listing_id, price=draft.price, currency=draft.currency, quantity=draft.quantity
        )
    )
    mismatches.extend(compare_item(item, draft.image_urls, draft.quantity, sku))
    return mismatches


def publish_single(
    inventory: InventoryApi,
    draft: ListingDraft,
    state: PublishState,
    reservation: OperationReservation,
    base: dict[str, Any],
) -> PublishResult:
    sku = draft.sku
    state.skus = [sku]
    language = draft.content_language
    state.stage = "inventory_item"
    inventory.put_inventory_item(sku, build_inventory_item_payload(draft), language=language, reservation=reservation)
    state.outcomes.append(SkuOutcome(sku=sku, step="inventory_item", ok=True))

    state.stage = "offer"
    synced = sync_offer(
        inventory,
        draft,
        sku=sku,
        price=draft.price,
        quantity=draft.quantity,
        language=language,
        reservation=reservation,
    )
    state.offer_ids[sku] = synced.offer_id
    state.outcomes.append(SkuOutcome(sku=sku, step="offer", ok=True, offer_id=synced.offer_id))

    if synced.status == "PUBLISHED" and synced.listing_id:
        state.listing_id = synced.listing_id
        state.warnings.append("Offer уже опубликован: повторная публикация пропущена, выполнен read-back.")
    else:
        fetch_listing_fees(inventory, [synced.offer_id], state, reservation)
        state.stage = "publish"
        state.listing_id = inventory.publish_offer(synced.offer_id, reservation=reservation)

    state.stage = "readback"
    mismatches = verify_single(inventory, draft, state, reservation)
    if mismatches:
        return finish_with_mismatches(state, base, mismatches)
    return finish_success(state, base)
