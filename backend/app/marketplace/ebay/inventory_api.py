"""HTTP-клиент Sell Inventory API."""

from __future__ import annotations

from typing import Any

from app.marketplace.base import MarketplaceApiError
from app.marketplace.ebay.http import EbayHttp
from app.marketplace.ebay.inventory_readback import (
    BulkItemResult,
    GroupReadback,
    InventoryItemReadback,
    OfferReadback,
    iter_bulk_chunks,
    parse_bulk_responses,
)
from app.marketplace.ebay.rate_limit import OperationReservation

BUCKET = "inventory"
BULK_LIMIT = 25
_BASE = "/sell/inventory/v1"


def language_headers(language: str) -> dict[str, str]:
    return {"Content-Language": language, "Content-Type": "application/json"}


class InventoryApi:
    """Sell Inventory API (user token)."""

    def __init__(self, http: EbayHttp) -> None:
        self._http = http

    def put_inventory_item(
        self, sku: str, payload: dict[str, Any], *, language: str, reservation: OperationReservation | None = None
    ) -> None:
        """`createOrReplaceInventoryItem` (идемпотентен по SKU)."""
        self._http.request(
            "PUT",
            f"{_BASE}/inventory_item/{sku}",
            bucket=BUCKET,
            json=payload,
            headers=language_headers(language),
            expected=(200, 204),
            reservation=reservation,
        )

    def get_inventory_item(
        self, sku: str, *, reservation: OperationReservation | None = None
    ) -> InventoryItemReadback | None:
        """`getInventoryItem`; 404 → None."""
        try:
            payload = self._http.get_json(f"{_BASE}/inventory_item/{sku}", bucket=BUCKET, reservation=reservation)
        except MarketplaceApiError as exc:
            if exc.status_code == 404:
                return None
            raise
        return InventoryItemReadback.from_json(sku, payload)

    def bulk_put_inventory_items(
        self, items: list[tuple[str, dict[str, Any]]], *, language: str, reservation: OperationReservation | None = None
    ) -> list[BulkItemResult]:
        """`bulkCreateOrReplaceInventoryItem` (до 25 SKU за вызов)."""
        results: list[BulkItemResult] = []
        for chunk in iter_bulk_chunks(items, limit=BULK_LIMIT):
            body = {
                "requests": [{"sku": sku, "locale": language.replace("-", "_"), **payload} for sku, payload in chunk]
            }
            response = self._http.request(
                "POST",
                f"{_BASE}/bulk_create_or_replace_inventory_item",
                bucket=BUCKET,
                json=body,
                headers=language_headers(language),
                expected=(200, 207),
                reservation=reservation,
            )
            results.extend(parse_bulk_responses(response.json(), key_field="sku"))
        return results

    def put_inventory_item_group(
        self, key: str, payload: dict[str, Any], *, language: str, reservation: OperationReservation | None = None
    ) -> None:
        """`createOrReplaceInventoryItemGroup`."""
        self._http.request(
            "PUT",
            f"{_BASE}/inventory_item_group/{key}",
            bucket=BUCKET,
            json=payload,
            headers=language_headers(language),
            expected=(200, 204),
            reservation=reservation,
        )

    def get_inventory_item_group(
        self, key: str, *, reservation: OperationReservation | None = None
    ) -> GroupReadback | None:
        """`getInventoryItemGroup`; 404 → None."""
        try:
            payload = self._http.get_json(f"{_BASE}/inventory_item_group/{key}", bucket=BUCKET, reservation=reservation)
        except MarketplaceApiError as exc:
            if exc.status_code == 404:
                return None
            raise
        return GroupReadback.from_json(key, payload)

    def find_offers(
        self, sku: str, marketplace_id: str, *, reservation: OperationReservation | None = None
    ) -> list[OfferReadback]:
        """`getOffers` по SKU и marketplace; 404 (нет offers) → пустой список."""
        try:
            payload = self._http.get_json(
                f"{_BASE}/offer",
                bucket=BUCKET,
                params={"sku": sku, "marketplace_id": marketplace_id},
                reservation=reservation,
            )
        except MarketplaceApiError as exc:
            if exc.status_code == 404:
                return []
            raise
        return [OfferReadback.from_json(item) for item in payload.get("offers", []) if isinstance(item, dict)]

    def get_offer(self, offer_id: str, *, reservation: OperationReservation | None = None) -> OfferReadback | None:
        """`getOffer`; 404 → None."""
        try:
            payload = self._http.get_json(f"{_BASE}/offer/{offer_id}", bucket=BUCKET, reservation=reservation)
        except MarketplaceApiError as exc:
            if exc.status_code == 404:
                return None
            raise
        return OfferReadback.from_json(payload)

    def create_offer(
        self, payload: dict[str, Any], *, language: str, reservation: OperationReservation | None = None
    ) -> str:
        """`createOffer` → `offerId`."""
        response = self._http.request(
            "POST",
            f"{_BASE}/offer",
            bucket=BUCKET,
            json=payload,
            headers=language_headers(language),
            expected=(200, 201),
            reservation=reservation,
        )
        offer_id = str(response.json().get("offerId", ""))
        if not offer_id:
            raise MarketplaceApiError(message="createOffer не вернул offerId.", status_code=502)
        return offer_id

    def update_offer(
        self, offer_id: str, payload: dict[str, Any], *, language: str, reservation: OperationReservation | None = None
    ) -> None:
        """`updateOffer` для существующего неопубликованного offer."""
        self._http.request(
            "PUT",
            f"{_BASE}/offer/{offer_id}",
            bucket=BUCKET,
            json=payload,
            headers=language_headers(language),
            expected=(200, 204),
            reservation=reservation,
        )

    def bulk_create_offers(
        self, payloads: list[dict[str, Any]], *, language: str, reservation: OperationReservation | None = None
    ) -> list[BulkItemResult]:
        """`bulkCreateOffer` (до 25 offers за вызов); ключ результата — `sku`."""
        results: list[BulkItemResult] = []
        for chunk in iter_bulk_chunks(payloads, limit=BULK_LIMIT):
            response = self._http.request(
                "POST",
                f"{_BASE}/bulk_create_offer",
                bucket=BUCKET,
                json={"requests": chunk},
                headers=language_headers(language),
                expected=(200, 207),
                reservation=reservation,
            )
            results.extend(parse_bulk_responses(response.json(), key_field="sku"))
        return results

    def get_listing_fees(
        self, offer_ids: list[str], *, reservation: OperationReservation | None = None
    ) -> list[dict[str, Any]]:
        """`getListingFees`: предполагаемые сборы до публикации (информационно)."""
        response = self._http.request(
            "POST",
            f"{_BASE}/offer/get_listing_fees",
            bucket=BUCKET,
            json={"offers": [{"offerId": offer_id} for offer_id in offer_ids]},
            expected=(200,),
            reservation=reservation,
        )
        return [item for item in response.json().get("feeSummaries", []) if isinstance(item, dict)]

    def publish_offer(self, offer_id: str, *, reservation: OperationReservation | None = None) -> str:
        """`publishOffer` → `listingId`."""
        response = self._http.request(
            "POST", f"{_BASE}/offer/{offer_id}/publish", bucket=BUCKET, expected=(200,), reservation=reservation
        )
        listing_id = str(response.json().get("listingId", ""))
        if not listing_id:
            raise MarketplaceApiError(message="publishOffer не вернул listingId.", status_code=502)
        return listing_id

    def publish_group(self, key: str, marketplace_id: str, *, reservation: OperationReservation | None = None) -> str:
        """`publishOfferByInventoryItemGroup` → `listingId` вариативного листинга."""
        response = self._http.request(
            "POST",
            f"{_BASE}/offer/publish_by_inventory_item_group",
            bucket=BUCKET,
            json={"inventoryItemGroupKey": key, "marketplaceId": marketplace_id},
            expected=(200,),
            reservation=reservation,
        )
        listing_id = str(response.json().get("listingId", ""))
        if not listing_id:
            raise MarketplaceApiError(message="publishByInventoryItemGroup не вернул listingId.", status_code=502)
        return listing_id

    def bulk_publish_offers(
        self, offer_ids: list[str], *, reservation: OperationReservation | None = None
    ) -> list[BulkItemResult]:
        """`bulkPublishOffer` для набора независимых single-SKU offers; ключ результата — `offerId`."""
        results: list[BulkItemResult] = []
        for chunk in iter_bulk_chunks(offer_ids, limit=BULK_LIMIT):
            response = self._http.request(
                "POST",
                f"{_BASE}/bulk_publish_offer",
                bucket=BUCKET,
                json={"requests": [{"offerId": offer_id} for offer_id in chunk]},
                expected=(200, 207),
                reservation=reservation,
            )
            results.extend(parse_bulk_responses(response.json(), key_field="offerId"))
        return results
