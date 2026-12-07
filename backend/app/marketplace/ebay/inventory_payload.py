"""Построители payload Sell Inventory API (без HTTP)."""

from __future__ import annotations

from typing import Any

from app.marketplace.base import ListingDraft, ListingVariant


def _product(
    draft: ListingDraft, *, aspects: dict[str, list[str]], image_urls: list[str], gtin: str | None, mpn: str | None
) -> dict[str, Any]:
    product: dict[str, Any] = {
        "title": draft.title,
        "description": draft.description,
        "aspects": aspects,
        "imageUrls": image_urls,
    }
    if draft.brand:
        product["brand"] = draft.brand
    if mpn:
        product["mpn"] = mpn
    if gtin:
        product["ean"] = [gtin]
    if draft.epid and draft.epid_confirmed:
        product["epid"] = draft.epid
    return product


def build_inventory_item_payload(draft: ListingDraft) -> dict[str, Any]:
    """Payload single-SKU inventory item."""
    return {
        "product": _product(draft, aspects=draft.aspects, image_urls=draft.image_urls, gtin=draft.gtin, mpn=draft.mpn),
        "condition": draft.condition,
        "availability": {"shipToLocationAvailability": {"quantity": draft.quantity}},
    }


def build_variant_item_payload(draft: ListingDraft, variant: ListingVariant) -> dict[str, Any]:
    """Payload inventory item варианта: общие aspects + значения вариации."""
    aspects = {**draft.aspects, **variant.aspects}
    images = variant.image_urls or draft.image_urls
    return {
        "product": _product(
            draft, aspects=aspects, image_urls=images, gtin=variant.gtin or draft.gtin, mpn=variant.mpn or draft.mpn
        ),
        "condition": draft.condition,
        "availability": {"shipToLocationAvailability": {"quantity": variant.quantity}},
    }


def build_group_payload(draft: ListingDraft) -> dict[str, Any]:
    """Payload `inventory item group`: variesBy.specifications строятся из значений вариантов в порядке появления."""
    specifications: list[dict[str, Any]] = []
    for name in draft.varies_by:
        values: list[str] = []
        for variant in draft.variants:
            for key, vals in variant.aspects.items():
                if key.lower() == name.lower():
                    values.extend(v for v in vals if v not in values)
        specifications.append({"name": name, "values": values})
    common = {k: v for k, v in draft.aspects.items() if k.lower() not in {n.lower() for n in draft.varies_by}}
    payload: dict[str, Any] = {
        "inventoryItemGroupKey": draft.sku,
        "title": draft.title,
        "description": draft.description,
        "aspects": common,
        "imageUrls": draft.image_urls,
        "variantSkus": [variant.sku for variant in draft.variants],
        "variesBy": {"specifications": specifications},
    }
    if draft.aspects_image_varies_by:
        payload["variesBy"]["aspectsImageVariesBy"] = draft.aspects_image_varies_by
    if draft.brand:
        payload["brand"] = draft.brand
    return payload


def build_offer_payload(
    draft: ListingDraft, *, sku: str, price: str, quantity: int, marketplace_id: str | None = None
) -> dict[str, Any]:
    """Payload Offer с явно подтверждённой ценой и количеством."""
    policies = draft.policies
    return {
        "sku": sku,
        "marketplaceId": marketplace_id or draft.marketplace_id,
        "format": "FIXED_PRICE",
        "availableQuantity": quantity,
        "categoryId": draft.category_id,
        "listingDescription": draft.description,
        "merchantLocationKey": draft.merchant_location_key,
        "listingPolicies": {
            "fulfillmentPolicyId": policies.fulfillment_policy_id,
            "paymentPolicyId": policies.payment_policy_id,
            "returnPolicyId": policies.return_policy_id,
        },
        "pricingSummary": {"price": {"value": price, "currency": draft.currency}},
    }


def format_price(value: Any) -> str:
    """Цена строкой с двумя знаками (формат eBay)."""
    return f"{value:.2f}"
