"""Inventory API eBay: single SKU, вариативная группа, Offer, publish и read-back формы.

Модуль отделяет чистые построители payload (`build_*`) от HTTP-клиента (`InventoryApi`) и от разбора
read-back ответов (`*Readback`), чтобы сценарии публикации можно было проверять детерминированно.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.marketplace.base import ListingDraft, ListingVariant, MarketplaceApiError
from app.marketplace.ebay.http import EbayHttp
from app.marketplace.ebay.rate_limit import OperationReservation

BUCKET = "inventory"
BULK_LIMIT = 25
_BASE = "/sell/inventory/v1"


def _language_headers(language: str) -> dict[str, str]:
    return {"Content-Language": language, "Content-Type": "application/json"}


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


# --- read-back формы -------------------------------------------------------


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


class InventoryApi:
    """Sell Inventory API (user token)."""

    def __init__(self, http: EbayHttp) -> None:
        self._http = http

    # --- inventory item ---
    def put_inventory_item(
        self, sku: str, payload: dict[str, Any], *, language: str, reservation: OperationReservation | None = None
    ) -> None:
        """`createOrReplaceInventoryItem` (идемпотентен по SKU)."""
        self._http.request(
            "PUT",
            f"{_BASE}/inventory_item/{sku}",
            bucket=BUCKET,
            json=payload,
            headers=_language_headers(language),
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
        for start in range(0, len(items), BULK_LIMIT):
            chunk = items[start : start + BULK_LIMIT]
            body = {
                "requests": [{"sku": sku, "locale": language.replace("-", "_"), **payload} for sku, payload in chunk]
            }
            response = self._http.request(
                "POST",
                f"{_BASE}/bulk_create_or_replace_inventory_item",
                bucket=BUCKET,
                json=body,
                headers=_language_headers(language),
                expected=(200, 207),
                reservation=reservation,
            )
            results.extend(parse_bulk_responses(response.json(), key_field="sku"))
        return results

    # --- inventory item group ---
    def put_inventory_item_group(
        self, key: str, payload: dict[str, Any], *, language: str, reservation: OperationReservation | None = None
    ) -> None:
        """`createOrReplaceInventoryItemGroup`."""
        self._http.request(
            "PUT",
            f"{_BASE}/inventory_item_group/{key}",
            bucket=BUCKET,
            json=payload,
            headers=_language_headers(language),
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

    # --- offers ---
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
            headers=_language_headers(language),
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
            headers=_language_headers(language),
            expected=(200, 204),
            reservation=reservation,
        )

    def bulk_create_offers(
        self, payloads: list[dict[str, Any]], *, language: str, reservation: OperationReservation | None = None
    ) -> list[BulkItemResult]:
        """`bulkCreateOffer` (до 25 offers за вызов); ключ результата — `sku`."""
        results: list[BulkItemResult] = []
        for start in range(0, len(payloads), BULK_LIMIT):
            chunk = payloads[start : start + BULK_LIMIT]
            response = self._http.request(
                "POST",
                f"{_BASE}/bulk_create_offer",
                bucket=BUCKET,
                json={"requests": chunk},
                headers=_language_headers(language),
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
        for start in range(0, len(offer_ids), BULK_LIMIT):
            chunk = offer_ids[start : start + BULK_LIMIT]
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
