"""Inventory API: форма payload, bulk и read-back разбор."""

from __future__ import annotations

from decimal import Decimal

import httpx
import pytest

from app.marketplace.base import MarketplaceApiError
from app.marketplace.ebay.adapter import EbayMarketplaceAdapter
from app.marketplace.ebay.inventory import (
    GroupReadback,
    InventoryItemReadback,
    OfferReadback,
    build_group_payload,
    build_inventory_item_payload,
    build_offer_payload,
    build_variant_item_payload,
    format_price,
    parse_bulk_responses,
)
from tests.unit.stage7.conftest import make_draft, make_variation_draft
from tests.unit.stage7.fake_ebay import FakeEbay


def test_single_item_payload_shape() -> None:
    draft = make_draft(gtin="0123456789012", mpn="M-1", epid="E1", epid_confirmed=True)
    payload = build_inventory_item_payload(draft)

    assert payload["condition"] == "NEW"
    assert payload["availability"] == {"shipToLocationAvailability": {"quantity": 3}}
    product = payload["product"]
    assert product["title"] == "Test phone"
    assert product["aspects"] == {"Brand": ["Acme"]}
    assert product["imageUrls"] == draft.image_urls
    assert product["ean"] == ["0123456789012"] and product["mpn"] == "M-1" and product["brand"] == "Acme"
    assert product["epid"] == "E1"


def test_unconfirmed_epid_is_never_sent() -> None:
    payload = build_inventory_item_payload(make_draft(epid="E1", epid_confirmed=False))
    assert "epid" not in payload["product"]


def test_variant_and_group_payloads() -> None:
    draft = make_variation_draft(aspects={"Brand": ["Acme"], "Color": ["ignored"]})
    variant = draft.variants[0]
    item = build_variant_item_payload(draft, variant)
    assert item["product"]["aspects"]["Color"] == ["Red"]
    assert item["availability"]["shipToLocationAvailability"]["quantity"] == 2
    assert item["product"]["imageUrls"] == draft.image_urls

    group = build_group_payload(draft)
    assert group["inventoryItemGroupKey"] == "GROUP-1"
    assert group["aspects"] == {"Brand": ["Acme"]}  # varying aspects не дублируются в общих
    assert group["variantSkus"] == ["SKU-RED", "SKU-BLUE"]
    assert group["variesBy"] == {
        "specifications": [{"name": "Color", "values": ["Red", "Blue"]}],
        "aspectsImageVariesBy": ["Color"],
    }
    assert group["brand"] == "Acme"

    plain = build_group_payload(make_variation_draft(aspects_image_varies_by=[], brand=None))
    assert "aspectsImageVariesBy" not in plain["variesBy"] and "brand" not in plain


def test_offer_payload_contains_confirmed_price_and_policies() -> None:
    draft = make_draft()
    payload = build_offer_payload(draft, sku="SKU-1", price=format_price(draft.price), quantity=3)
    assert payload["pricingSummary"]["price"] == {"value": "19.99", "currency": "USD"}
    assert payload["availableQuantity"] == 3
    assert payload["format"] == "FIXED_PRICE" and payload["marketplaceId"] == "EBAY_US"
    assert payload["listingPolicies"] == {"fulfillmentPolicyId": "F1", "paymentPolicyId": "P1", "returnPolicyId": "R1"}
    assert payload["merchantLocationKey"] == "LOC1" and payload["categoryId"] == "9355"
    assert format_price(Decimal("5")) == "5.00"


def test_readback_parsers() -> None:
    item = InventoryItemReadback.from_json(
        "S",
        {
            "product": {"imageUrls": ["u"], "aspects": {"A": ["1"]}},
            "condition": "NEW",
            "availability": {"shipToLocationAvailability": {"quantity": 2}},
        },
    )
    assert (item.sku, item.image_urls, item.quantity, item.condition, item.aspects) == (
        "S",
        ["u"],
        2,
        "NEW",
        {"A": ["1"]},
    )
    empty = InventoryItemReadback.from_json("S", {})
    assert empty.image_urls == [] and empty.quantity is None

    offer = OfferReadback.from_json(
        {
            "offerId": "O",
            "sku": "S",
            "status": "PUBLISHED",
            "listing": {"listingId": "L"},
            "pricingSummary": {"price": {"value": "1.00", "currency": "USD"}},
            "availableQuantity": 1,
            "categoryId": "9",
            "marketplaceId": "EBAY_US",
        }
    )
    assert (offer.listing_id, offer.price, offer.currency, offer.quantity, offer.category_id) == (
        "L",
        "1.00",
        "USD",
        1,
        "9",
    )
    assert OfferReadback.from_json({"offerId": "O"}).listing_id is None

    group = GroupReadback.from_json("G", {"imageUrls": ["u"], "variantSkus": ["a", "b"]})
    assert (group.key, group.image_urls, group.variant_skus) == ("G", ["u"], ["a", "b"])


def test_parse_bulk_responses() -> None:
    results = parse_bulk_responses(
        {
            "responses": [
                {"sku": "A", "statusCode": 200},
                {"sku": "B", "statusCode": 400, "errors": [{"errorId": 1, "message": "bad"}]},
                {"sku": "C", "statusCode": 400, "errors": [{"errorId": 7}]},
                {"offerId": "O1", "statusCode": 200, "listingId": "L1"},
            ]
        },
        key_field="sku",
    )
    assert [r.ok for r in results] == [True, False, False, True]
    assert results[1].error_message == "bad"
    assert results[2].error_message == "7"
    assert results[0].error_message is None
    assert results[3].listing_id == "L1" and results[3].offer_id == "O1"


def test_bulk_calls_chunk_by_25(adapter: EbayMarketplaceAdapter, fake: FakeEbay) -> None:
    """60 SKU разбиваются на 3 bulk-вызова (25+25+10)."""
    items = [(f"S{i}", {"product": {"title": "t"}}) for i in range(60)]
    results = adapter.inventory.bulk_put_inventory_items(items, language="en-US")
    assert len(results) == 60 and all(r.ok for r in results)
    assert fake.count("POST", "bulk_create_or_replace_inventory_item") == 3


def test_bulk_publish_offers_and_update_offer(adapter: EbayMarketplaceAdapter, fake: FakeEbay) -> None:
    fake.overrides.append(
        (
            "POST",
            "/sell/inventory/v1/bulk_publish_offer",
            httpx.Response(
                200,
                json={
                    "responses": [
                        {"offerId": "O1", "statusCode": 200, "listingId": "L1"},
                        {"offerId": "O2", "statusCode": 400, "errors": [{"message": "no"}]},
                    ]
                },
            ),
        )
    )
    results = adapter.inventory.bulk_publish_offers(["O1", "O2"])
    assert [(r.key, r.ok, r.listing_id) for r in results] == [("O1", True, "L1"), ("O2", False, None)]

    offer_id = adapter.inventory.create_offer(
        build_offer_payload(make_draft(), sku="S", price="1.00", quantity=1), language="en-US"
    )
    adapter.inventory.update_offer(offer_id, {"availableQuantity": 9}, language="en-US")
    assert fake.offers[offer_id]["availableQuantity"] == 9


@pytest.mark.parametrize(
    ("path_regex", "call"),
    [
        (r"/sell/inventory/v1/offer", "create"),
        (r"/sell/inventory/v1/offer/[^/]+/publish", "publish"),
        (r"/sell/inventory/v1/offer/publish_by_inventory_item_group", "group"),
    ],
)
def test_missing_ids_in_responses_raise(
    adapter: EbayMarketplaceAdapter, fake: FakeEbay, path_regex: str, call: str
) -> None:
    fake.overrides.append(("POST", path_regex, httpx.Response(200, json={})))
    with pytest.raises(MarketplaceApiError):
        if call == "create":
            adapter.inventory.create_offer({"sku": "S"}, language="en-US")
        elif call == "publish":
            adapter.inventory.publish_offer("O1")
        else:
            adapter.inventory.publish_group("G", "EBAY_US")
