"""Inventory API eBay: реэкспорт payload, read-back и HTTP-клиента (обратная совместимость импортов)."""

from app.marketplace.ebay.inventory_api import BUCKET, BULK_LIMIT, InventoryApi
from app.marketplace.ebay.inventory_payload import (
    build_group_payload,
    build_inventory_item_payload,
    build_offer_payload,
    build_variant_item_payload,
    format_price,
)
from app.marketplace.ebay.inventory_readback import (
    BulkItemResult,
    GroupReadback,
    InventoryItemReadback,
    OfferReadback,
    parse_bulk_responses,
)

__all__ = [
    "BUCKET",
    "BULK_LIMIT",
    "BulkItemResult",
    "GroupReadback",
    "InventoryApi",
    "InventoryItemReadback",
    "OfferReadback",
    "build_group_payload",
    "build_inventory_item_payload",
    "build_offer_payload",
    "build_variant_item_payload",
    "format_price",
    "parse_bulk_responses",
]
