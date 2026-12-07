"""MockMarketplaceAdapter (только unit-тесты) и соответствие общему контракту."""

from __future__ import annotations

from app.marketplace.base import MarketplaceAdapter, PublicationRef
from app.marketplace.ebay.adapter import EbayMarketplaceAdapter
from app.marketplace.mock import MockMarketplaceAdapter
from app.schemas.enums import PublicationStatus
from tests.unit.stage7.conftest import make_draft, make_settings, make_variation_draft


def test_both_adapters_satisfy_protocol() -> None:
    assert isinstance(MockMarketplaceAdapter(), MarketplaceAdapter)
    ebay = EbayMarketplaceAdapter(make_settings())
    assert isinstance(ebay, MarketplaceAdapter)
    ebay.close()
    assert MockMarketplaceAdapter.marketplace_code == "mock" and EbayMarketplaceAdapter.marketplace_code == "ebay"


def test_publish_and_get_publication() -> None:
    adapter = MockMarketplaceAdapter()
    result = adapter.publish(make_draft(), idempotency_key="k")

    assert result.status is PublicationStatus.PUBLISHED and result.confirmed_via_readback
    snapshot = adapter.get_publication(PublicationRef(sku="SKU-1"))
    assert snapshot.found and snapshot.listing_id == result.listing_id
    assert not adapter.get_publication(PublicationRef(sku="x")).found


def test_idempotency_and_fingerprint_conflict() -> None:
    adapter = MockMarketplaceAdapter()
    first = adapter.publish(make_draft(), idempotency_key="k")
    again = adapter.publish(make_draft(), idempotency_key="k")
    assert again is first and adapter.publish_calls == 1

    conflict = adapter.publish(make_draft(title="Другое"), idempotency_key="k")
    assert conflict.error_code == "FINGERPRINT_CONFLICT"


def test_not_connected_and_readiness_failure() -> None:
    assert (
        MockMarketplaceAdapter(connected=False).publish(make_draft(), idempotency_key="k").error_code
        == "CONNECTION_REQUIRED"
    )
    blocked = MockMarketplaceAdapter().publish(make_draft(price_confirmed=False), idempotency_key="k")
    assert blocked.error_code == "READINESS_FAILED"
    assert MockMarketplaceAdapter().validate_listing(make_draft(), current_card_version=3).ready is False


def test_scenarios() -> None:
    timeout = MockMarketplaceAdapter(scenario="timeout").publish(make_draft(), idempotency_key="k")
    assert timeout.status is PublicationStatus.UNCONFIRMED and timeout.retryable

    partial = MockMarketplaceAdapter(scenario="partial").publish(make_variation_draft(), idempotency_key="k")
    assert partial.partial and partial.error_code == "PARTIAL_SUCCESS"
    single = MockMarketplaceAdapter(scenario="partial").publish(make_draft(), idempotency_key="k")
    assert single.status is PublicationStatus.PUBLISHED

    api = MockMarketplaceAdapter(scenario="api_error").publish(make_draft(), idempotency_key="k")
    assert api.error_code == "API_ERROR"

    mismatch = MockMarketplaceAdapter(scenario="readback_mismatch").publish(make_draft(), idempotency_key="k")
    assert mismatch.status is PublicationStatus.UNCONFIRMED and not mismatch.confirmed_via_readback


def test_variation_publish_in_mock() -> None:
    adapter = MockMarketplaceAdapter()
    result = adapter.publish(make_variation_draft(), idempotency_key="v")
    assert result.inventory_item_group_key == "GROUP-1" and set(result.offer_ids) == {"SKU-RED", "SKU-BLUE"}
    assert adapter.get_publication(PublicationRef(inventory_item_group_key="GROUP-1")).found
