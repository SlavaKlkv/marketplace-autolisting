from __future__ import annotations

from typing import Any

from app.marketplace.base import ListingDraft, PublishResult, SkuOutcome
from app.marketplace.ebay.inventory import (
    InventoryApi,
    build_group_payload,
    build_offer_payload,
    build_variant_item_payload,
    format_price,
)
from app.marketplace.ebay.publish.offers import fetch_listing_fees
from app.marketplace.ebay.publish.readback import compare_item, compare_offer
from app.marketplace.ebay.publish.results import finish_success, finish_with_mismatches, partial
from app.marketplace.ebay.publish.state import PublishState
from app.marketplace.ebay.rate_limit import OperationReservation


def outcomes_from_bulk(results: list[Any], step: str, expected_keys: list[str]) -> list[SkuOutcome]:
    by_key = {result.key: result for result in results}
    outcomes: list[SkuOutcome] = []
    for key in expected_keys:
        result = by_key.get(key)
        if result is None:
            outcomes.append(
                SkuOutcome(
                    sku=key, step=step, ok=False, error_code="MISSING_RESPONSE", message="Нет строки в ответе bulk."
                )
            )
        elif result.ok:
            outcomes.append(SkuOutcome(sku=key, step=step, ok=True, offer_id=result.offer_id))
        else:
            outcomes.append(
                SkuOutcome(
                    sku=key, step=step, ok=False, error_code=str(result.status_code), message=result.error_message
                )
            )
    return outcomes


def verify_variation(
    inventory: InventoryApi,
    draft: ListingDraft,
    state: PublishState,
    reservation: OperationReservation,
) -> list[str]:
    mismatches: list[str] = []
    group = inventory.get_inventory_item_group(draft.sku, reservation=reservation)
    if group is None:
        mismatches.append("inventory item group не найден")
    else:
        if group.image_urls != draft.image_urls:
            mismatches.append("imageUrls группы не совпадают")
        if set(group.variant_skus) != {v.sku for v in draft.variants}:
            mismatches.append("variantSkus группы не совпадают")
    for variant in draft.variants:
        price = variant.price if variant.price is not None else draft.price
        offer = inventory.get_offer(state.offer_ids[variant.sku], reservation=reservation)
        item = inventory.get_inventory_item(variant.sku, reservation=reservation)
        mismatches.extend(
            compare_offer(
                offer, listing_id=state.listing_id, price=price, currency=draft.currency, quantity=variant.quantity
            )
        )
        mismatches.extend(compare_item(item, variant.image_urls or draft.image_urls, variant.quantity, variant.sku))
    return mismatches


def publish_variation(
    inventory: InventoryApi,
    draft: ListingDraft,
    state: PublishState,
    reservation: OperationReservation,
    base: dict[str, Any],
) -> PublishResult:
    language = draft.content_language
    state.group_key = draft.sku
    state.skus = [variant.sku for variant in draft.variants]
    total = len(draft.variants)

    state.stage = "inventory_item"
    results = inventory.bulk_put_inventory_items(
        [(variant.sku, build_variant_item_payload(draft, variant)) for variant in draft.variants],
        language=language,
        reservation=reservation,
    )
    outcomes = outcomes_from_bulk(results, "inventory_item", state.skus)
    state.outcomes.extend(outcomes)
    failed = [o for o in outcomes if not o.ok]
    if failed:
        return partial(state, base, failed, total)

    state.stage = "group"
    inventory.put_inventory_item_group(
        draft.sku, build_group_payload(draft), language=language, reservation=reservation
    )

    state.stage = "offer"
    to_create: list[dict[str, Any]] = []
    live_listing_ids: set[str | None] = set()
    for variant in draft.variants:
        price = variant.price if variant.price is not None else draft.price
        payload = build_offer_payload(draft, sku=variant.sku, price=format_price(price), quantity=variant.quantity)
        existing = next(iter(inventory.find_offers(variant.sku, draft.marketplace_id, reservation=reservation)), None)
        if existing is None:
            to_create.append(payload)
        else:
            inventory.update_offer(existing.offer_id, payload, language=language, reservation=reservation)
            state.offer_ids[variant.sku] = existing.offer_id
            live_listing_ids.add(existing.listing_id if existing.status == "PUBLISHED" else None)
            state.outcomes.append(SkuOutcome(sku=variant.sku, step="offer", ok=True, offer_id=existing.offer_id))
    if to_create:
        created = inventory.bulk_create_offers(to_create, language=language, reservation=reservation)
        offer_outcomes = outcomes_from_bulk(created, "offer", [p["sku"] for p in to_create])
        state.outcomes.extend(offer_outcomes)
        for result in created:
            if result.ok and result.offer_id:
                state.offer_ids[result.key] = result.offer_id
        failed = [o for o in offer_outcomes if not o.ok]
        if failed:
            return partial(state, base, failed, total)

    already_live = not to_create and len(live_listing_ids) == 1 and None not in live_listing_ids
    if already_live:
        state.listing_id = next(iter(live_listing_ids))
        state.warnings.append("Группа уже опубликована: повторная публикация пропущена, выполнен read-back.")
    else:
        fetch_listing_fees(inventory, list(state.offer_ids.values()), state, reservation)
        state.stage = "publish"
        state.listing_id = inventory.publish_group(draft.sku, draft.marketplace_id, reservation=reservation)

    state.stage = "readback"
    mismatches = verify_variation(inventory, draft, state, reservation)
    if mismatches:
        return finish_with_mismatches(state, base, mismatches)
    return finish_success(state, base)
