"""Разбор read-back ответов Sell Inventory API."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(slots=True)
class InventoryItemReadback:
    """Состояние inventory item после GET."""

    sku: str
    image_urls: list[str] = field(default_factory=list)
    quantity: int | None = None
    condition: str | None = None
    aspects: dict[str, list[str]] = field(default_factory=dict)

    @classmethod
    def from_json(cls, sku: str, payload: dict[str, Any]) -> InventoryItemReadback:
        product = payload.get("product") or {}
        availability = (payload.get("availability") or {}).get("shipToLocationAvailability") or {}
        return cls(
            sku=str(payload.get("sku", sku)),
            image_urls=[str(u) for u in product.get("imageUrls", [])],
            quantity=availability.get("quantity"),
            condition=payload.get("condition"),
            aspects={str(k): [str(v) for v in vals] for k, vals in (product.get("aspects") or {}).items()},
        )


@dataclass(slots=True)
class OfferReadback:
    """Состояние Offer после GET."""

    offer_id: str
    sku: str
    status: str
    listing_id: str | None = None
    price: str | None = None
    currency: str | None = None
    quantity: int | None = None
    category_id: str | None = None
    marketplace_id: str | None = None

    @classmethod
    def from_json(cls, payload: dict[str, Any]) -> OfferReadback:
        price = (payload.get("pricingSummary") or {}).get("price") or {}
        listing = payload.get("listing") or {}
        return cls(
            offer_id=str(payload.get("offerId", "")),
            sku=str(payload.get("sku", "")),
            status=str(payload.get("status", "")),
            listing_id=str(listing["listingId"]) if listing.get("listingId") else None,
            price=str(price["value"]) if price.get("value") is not None else None,
            currency=price.get("currency"),
            quantity=payload.get("availableQuantity"),
            category_id=payload.get("categoryId"),
            marketplace_id=payload.get("marketplaceId"),
        )


@dataclass(slots=True)
class GroupReadback:
    """Состояние inventory item group после GET."""

    key: str
    image_urls: list[str] = field(default_factory=list)
    variant_skus: list[str] = field(default_factory=list)

    @classmethod
    def from_json(cls, key: str, payload: dict[str, Any]) -> GroupReadback:
        return cls(
            key=str(payload.get("inventoryItemGroupKey", key)),
            image_urls=[str(u) for u in payload.get("imageUrls", [])],
            variant_skus=[str(s) for s in payload.get("variantSkus", [])],
        )


@dataclass(slots=True)
class BulkItemResult:
    """Одна строка ответа bulk-операции."""

    key: str
    ok: bool
    status_code: int
    offer_id: str | None = None
    listing_id: str | None = None
    errors: list[dict[str, Any]] = field(default_factory=list)

    @property
    def error_message(self) -> str | None:
        """Первое сообщение об ошибке."""
        return str(self.errors[0].get("message", self.errors[0].get("errorId"))) if self.errors else None


def parse_bulk_responses(payload: dict[str, Any], *, key_field: str) -> list[BulkItemResult]:
    """Разбирает `responses[]` bulk-вызова (`statusCode` 2xx — успех)."""
    results: list[BulkItemResult] = []
    for item in payload.get("responses", []):
        code = int(item.get("statusCode", 0))
        results.append(
            BulkItemResult(
                key=str(item.get(key_field, "")),
                ok=200 <= code < 300,
                status_code=code,
                offer_id=str(item["offerId"]) if item.get("offerId") else None,
                listing_id=str(item["listingId"]) if item.get("listingId") else None,
                errors=[e for e in item.get("errors", []) if isinstance(e, dict)],
            )
        )
    return results


def iter_bulk_chunks[T](items: list[T], *, limit: int) -> list[list[T]]:
    """Разбивает список на чанки не больше `limit` (для bulk-эндпоинтов eBay)."""
    return [items[start : start + limit] for start in range(0, len(items), limit)]
