from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any

from app.marketplace.ebay.inventory import InventoryItemReadback, OfferReadback, format_price


def to_decimal(value: str) -> Decimal:
    try:
        return Decimal(value)
    except InvalidOperation:
        return Decimal("NaN")


def compare_offer(
    offer: OfferReadback | None, *, listing_id: str | None, price: Any, currency: str, quantity: int
) -> list[str]:
    if offer is None:
        return ["offer не найден при read-back"]
    problems: list[str] = []
    label = f"offer {offer.sku or offer.offer_id}"
    if offer.status != "PUBLISHED":
        problems.append(f"{label}: статус {offer.status!r}, ожидался PUBLISHED")
    if not listing_id or offer.listing_id != listing_id:
        problems.append(f"{label}: listingId {offer.listing_id!r} не совпал с {listing_id!r}")
    if offer.price is None or format_price(price) != format_price(to_decimal(offer.price)):
        problems.append(f"{label}: цена {offer.price!r} не совпала с подтверждённой")
    if offer.currency != currency:
        problems.append(f"{label}: валюта {offer.currency!r} не совпала с {currency!r}")
    if offer.quantity != quantity:
        problems.append(f"{label}: количество {offer.quantity!r} не совпало с {quantity!r}")
    return problems


def compare_item(item: InventoryItemReadback | None, expected_images: list[str], quantity: int, sku: str) -> list[str]:
    if item is None:
        return [f"inventory item {sku} не найден при read-back"]
    problems: list[str] = []
    if item.image_urls != expected_images:
        problems.append(f"{sku}: imageUrls не совпали с манифестом")
    if item.quantity != quantity:
        problems.append(f"{sku}: quantity {item.quantity!r} не совпало с {quantity!r}")
    return problems
