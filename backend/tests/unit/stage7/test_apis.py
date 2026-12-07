"""Taxonomy / Metadata / Account / Catalog / Feed / GraphQL-заглушки и readiness с данными площадки."""

from __future__ import annotations

import httpx
import pytest

from app.marketplace.base import ConnectionRequiredError, MarketplaceApiError
from app.marketplace.ebay.adapter import EbayMarketplaceAdapter
from app.marketplace.ebay.catalog import (
    CATALOG_SUPPORTED_MARKETPLACES,
    CatalogCandidate,
    EpidNotConfirmedError,
    apply_confirmed_epid,
)
from app.marketplace.ebay.feed import (
    GRAPHQL_LIFECYCLE_NOTE,
    SELLER_HUB_UPLOAD_AVAILABLE_IN_SANDBOX,
    FeedApi,
    SandboxFeatureUnavailableError,
    graphql_capabilities,
)
from tests.unit.stage7.conftest import NOW, make_draft, make_settings
from tests.unit.stage7.fake_ebay import FakeEbay


def test_taxonomy_tree_suggestions_leaves_and_aspects(adapter: EbayMarketplaceAdapter, fake: FakeEbay) -> None:
    suggestions = adapter.get_category_suggestions("phone")
    assert [(s.category_id, s.name, s.ancestors) for s in suggestions] == [("9355", "Cell Phones", ["Electronics"])]

    leaves = adapter.get_leaf_categories("1")
    assert [(leaf.category_id, leaf.path) for leaf in leaves] == [
        ("2", ["Root", "Leaf A"]),
        ("4", ["Root", "Mid", "Leaf B"]),
    ]

    aspects = adapter.get_category_aspects("9355")
    assert [(a.name, a.required, a.mode) for a in aspects] == [
        ("Brand", True, "FREE_TEXT"),
        ("Color", False, "SELECTION_ONLY"),
    ]
    assert aspects[1].allowed_values == ("Red", "Blue")
    assert aspects[1].enabled_for_variations is True
    # category tree id кешируется
    assert fake.count("GET", "get_default_category_tree_id") == 1


def test_taxonomy_application_token_is_used(adapter: EbayMarketplaceAdapter, fake: FakeEbay) -> None:
    adapter.get_category_aspects("9355")
    assert [t["grant_type"] for t in fake.token_calls] == ["client_credentials"]


def test_taxonomy_works_without_user_token(fake: FakeEbay) -> None:
    """Для Taxonomy достаточно client credentials: refresh token не нужен."""
    adapter = EbayMarketplaceAdapter(make_settings(ebay_sandbox_refresh_token=""))
    assert adapter.is_connected is False
    assert adapter.get_category_aspects("9355")
    adapter.close()


def test_taxonomy_missing_tree_id(adapter: EbayMarketplaceAdapter, fake: FakeEbay) -> None:
    fake.overrides.append(("GET", r"/commerce/taxonomy/v1/get_default_category_tree_id", httpx.Response(200, json={})))
    with pytest.raises(MarketplaceApiError):
        adapter.get_category_suggestions("x")


def test_metadata_and_regulatory_requirements(adapter: EbayMarketplaceAdapter, fake: FakeEbay) -> None:
    base = "/sell/metadata/v1/marketplace/EBAY_US"
    fake.overrides.append(
        (
            "GET",
            f"{base}/get_item_condition_policies",
            httpx.Response(200, json={"itemConditionPolicies": [{"categoryId": "9355"}]}),
        )
    )
    fake.overrides.append(
        (
            "GET",
            f"{base}/get_listing_structure_policies",
            httpx.Response(
                200, json={"listingStructurePolicies": [{"categoryId": "9355", "variationsSupported": True}]}
            ),
        )
    )
    fake.overrides.append(
        ("GET", f"{base}/get_extended_producer_responsibility_policies", httpx.Response(200, json={"x": 1}))
    )
    fake.overrides.append(("GET", f"{base}/get_regional_product_compliance_policies", httpx.Response(404, json={})))
    fake.overrides.append(("GET", f"{base}/get_product_safety_labels", httpx.Response(501, json={})))

    metadata = adapter.get_listing_metadata("9355")

    assert metadata["supports_variations"] is True
    assert metadata["item_conditions"]["itemConditionPolicies"][0]["categoryId"] == "9355"
    regulatory = metadata["regulatory"]
    assert regulatory["extended_producer_responsibility"] == {"available": True, "data": {"x": 1}}
    assert regulatory["regional_product_compliance"]["available"] is False
    assert regulatory["product_safety_labels"]["available"] is False
    assert "Sandbox" in regulatory["product_safety_labels"]["reason"]
    filters = [str(call) for call in fake.calls]
    assert filters  # вызовы были


def test_metadata_unknown_category_and_hard_error(adapter: EbayMarketplaceAdapter, fake: FakeEbay) -> None:
    base = "/sell/metadata/v1/marketplace/EBAY_US"
    fake.overrides.append(("GET", f"{base}/get_listing_structure_policies", httpx.Response(200, json={})))
    assert adapter.metadata.supports_variations("1") is None
    fake.overrides.append(
        ("GET", f"{base}/get_extended_producer_responsibility_policies", httpx.Response(500, json={}))
    )
    with pytest.raises(MarketplaceApiError):
        adapter.metadata.regulatory_requirements(["1"])


def test_account_overview_and_opt_in(adapter: EbayMarketplaceAdapter, fake: FakeEbay) -> None:
    fake.overrides.append(
        ("GET", "/sell/account/v1/privilege", httpx.Response(200, json={"sellerRegistrationCompleted": True}))
    )
    fake.overrides.append(
        ("GET", "/sell/account/v1/program/get_opted_in_programs", httpx.Response(200, json={"programs": []}))
    )
    fake.overrides.append(("POST", "/sell/account/v1/program/opt_in", httpx.Response(200)))

    overview = adapter.get_seller_account()
    assert overview["privileges"]["sellerRegistrationCompleted"] is True
    assert overview["policies"]["fulfillment"] == {"F1": "Ship"}
    assert overview["locations"] == [{"merchantLocationKey": "LOC1"}]
    assert adapter.account.ensure_business_policies() is True
    assert ("POST", "/sell/account/v1/program/opt_in") in fake.calls


def test_account_opt_in_skipped_when_already_opted(adapter: EbayMarketplaceAdapter, fake: FakeEbay) -> None:
    fake.overrides.append(
        (
            "GET",
            "/sell/account/v1/program/get_opted_in_programs",
            httpx.Response(200, json={"programs": [{"programType": "SELLING_POLICY_MANAGEMENT"}]}),
        )
    )
    assert adapter.account.ensure_business_policies() is False
    assert ("POST", "/sell/account/v1/program/opt_in") not in fake.calls


def test_catalog_search_candidates_and_epid_confirmation(adapter: EbayMarketplaceAdapter, fake: FakeEbay) -> None:
    fake.overrides.append(
        (
            "GET",
            "/commerce/catalog/v1_beta/product_summary/search",
            httpx.Response(
                200,
                json={
                    "productSummaries": [
                        {
                            "epid": "E123",
                            "title": "Acme Phone",
                            "brand": "Acme",
                            "mpn": ["M1"],
                            "gtin": ["0123456789012"],
                            "image": {"imageUrl": "https://i.ebayimg.sandbox.ebay.com/p.jpg"},
                            "aspects": [{"localizedName": "Color", "localizedValues": ["Red"]}],
                        },
                        {"title": "no epid"},
                    ]
                },
            ),
        )
    )
    result = adapter.search_catalog(gtin="0123456789012", aspect_filter="categoryId:9355")

    assert result.skipped is False
    assert len(result.candidates) == 1
    candidate = result.candidates[0]
    assert (candidate.epid, candidate.brand, candidate.mpns, candidate.gtins) == (
        "E123",
        "Acme",
        ["M1"],
        ["0123456789012"],
    )
    assert candidate.aspects == {"Color": ["Red"]}
    assert candidate.image_url == "https://i.ebayimg.sandbox.ebay.com/p.jpg"

    draft = make_draft()
    # ePID без подтверждения применять нельзя
    with pytest.raises(EpidNotConfirmedError):
        adapter.confirm_epid(draft, candidate, confirmed_by_user=False)
    assert draft.epid is None
    confirmed = adapter.confirm_epid(draft, candidate, confirmed_by_user=True)
    assert (confirmed.epid, confirmed.epid_confirmed) == ("E123", True)
    assert confirmed.approved_fingerprint == draft.approved_fingerprint  # требуется повторное согласование


def test_catalog_query_required_and_epid_not_sent_unconfirmed(adapter: EbayMarketplaceAdapter) -> None:
    with pytest.raises(Exception) as info:
        adapter.search_catalog()
    assert getattr(info.value, "code", "") == "CATALOG_QUERY_REQUIRED"


def test_catalog_unsupported_marketplace_is_skipped_cleanly(fake: FakeEbay) -> None:
    """На неподдерживаемой площадке Catalog API пропускается без ошибки и без HTTP-вызова."""
    adapter = EbayMarketplaceAdapter(make_settings(ebay_sandbox_marketplace_id="EBAY_PL"))
    result = adapter.search_catalog(gtin="0123456789012")
    adapter.close()

    assert result.skipped is True
    assert "EBAY_PL" in (result.skip_reason or "")
    assert result.candidates == []
    assert fake.calls == []
    assert adapter.catalog.is_supported() is False
    assert {"EBAY_US", "EBAY_DE", "EBAY_GB"} <= CATALOG_SUPPORTED_MARKETPLACES
    assert "EBAY_PL" not in CATALOG_SUPPORTED_MARKETPLACES


def test_apply_confirmed_epid_helper() -> None:
    candidate = CatalogCandidate(epid="E1")
    updated = apply_confirmed_epid(make_draft(), candidate, confirmed_by_user=True)
    assert updated.epid == "E1"


def test_readiness_with_remote_data(adapter: EbayMarketplaceAdapter, fake: FakeEbay) -> None:
    """Полный readiness: aspects из Taxonomy, policies и locations из Account."""
    report = adapter.readiness(make_draft())
    assert report.ready is True and report.checked_remote is True

    fake.aspects[0]["aspectConstraint"]["aspectRequired"] = True
    fake.fulfillment.clear()
    fake.locations.clear()
    report = adapter.readiness(make_draft(aspects={}))
    found = {i.code for i in report.blocking}
    assert {"ASPECT_MISSING", "POLICY_NOT_FOUND", "LOCATION_NOT_FOUND"} <= found


def test_readiness_without_connection_reports_connection_required(fake: FakeEbay) -> None:
    adapter = EbayMarketplaceAdapter(make_settings(ebay_sandbox_client_secret=""), clock=lambda: NOW)
    report = adapter.readiness(make_draft())
    adapter.close()

    assert report.ready is False
    assert "CONNECTION_REQUIRED" in {i.code for i in report.blocking}
    assert fake.calls == []


def test_validate_listing_is_local(adapter: EbayMarketplaceAdapter, fake: FakeEbay) -> None:
    report = adapter.validate_listing(make_draft())
    assert report.ready is True
    assert fake.calls == []


def test_connection_status_has_no_secrets(adapter: EbayMarketplaceAdapter) -> None:
    status = adapter.connection_status()
    assert status == {
        "environment": "sandbox",
        "marketplace_id": "EBAY_US",
        "application_credentials": True,
        "user_authorization": True,
        "connected": True,
    }
    assert "secret" not in str(status).lower()


def test_listing_fees_passthrough(adapter: EbayMarketplaceAdapter, fake: FakeEbay) -> None:
    assert adapter.get_listing_fees(["OFF1"])[0]["marketplaceId"] == "EBAY_US"


def test_listing_fees_failure_is_warning_not_blocker(adapter: EbayMarketplaceAdapter, fake: FakeEbay) -> None:
    fake.fees_status = 500
    result = adapter.publish(make_draft(), idempotency_key="k1")
    assert result.confirmed_via_readback is True
    assert any("getListingFees" in w for w in result.warnings)


def test_feed_types_and_sandbox_limits(adapter: EbayMarketplaceAdapter, fake: FakeEbay) -> None:
    assert SELLER_HUB_UPLOAD_AVAILABLE_IN_SANDBOX is False
    assert "LMS_ACTIVE_INVENTORY_REPORT" in FeedApi.supported_feed_types()
    fake.overrides.append(
        (
            "POST",
            "/sell/feed/v1/task",
            httpx.Response(202, headers={"Location": "https://api.sandbox.ebay.com/sell/feed/v1/task/TASK9"}),
        )
    )
    fake.overrides.append(("GET", "/sell/feed/v1/task/TASK9", httpx.Response(200, json={"status": "COMPLETED"})))
    task_id = adapter.feed.create_task("LMS_ACTIVE_INVENTORY_REPORT")
    assert task_id == "TASK9"
    assert adapter.feed.get_task(task_id) == {"status": "COMPLETED"}
    with pytest.raises(Exception) as unsupported:
        adapter.feed.create_task("LMS_UNKNOWN")
    assert getattr(unsupported.value, "code", "") == "FEED_TYPE_UNSUPPORTED"
    with pytest.raises(SandboxFeatureUnavailableError) as seller_hub:
        FeedApi.upload_via_seller_hub(b"data")
    assert seller_hub.value.code == "SANDBOX_FEATURE_UNAVAILABLE"
    assert "Seller Hub" in seller_hub.value.message


def test_graphql_is_separate_lifecycle_stub() -> None:
    caps = graphql_capabilities()
    assert caps == {"implemented": False, "separate_lifecycle": True, "note": GRAPHQL_LIFECYCLE_NOTE}
    assert "Inventory" in GRAPHQL_LIFECYCLE_NOTE


def test_inventory_item_group_readback_404_is_none(adapter: EbayMarketplaceAdapter, fake: FakeEbay) -> None:
    assert adapter.inventory.get_inventory_item_group("none") is None
    assert adapter.inventory.get_inventory_item("none") is None
    assert adapter.inventory.get_offer("none") is None
    assert adapter.inventory.find_offers("none", "EBAY_US") == []


def test_inventory_readback_non_404_errors_propagate(adapter: EbayMarketplaceAdapter, fake: FakeEbay) -> None:
    for pattern in (
        r"/sell/inventory/v1/inventory_item/.*",
        r"/sell/inventory/v1/inventory_item_group/.*",
        r"/sell/inventory/v1/offer/.*",
    ):
        fake.overrides.append(("GET", pattern, httpx.Response(500, json={"errors": [{"message": "boom"}]})))
    with pytest.raises(MarketplaceApiError):
        adapter.inventory.get_inventory_item("a")
    with pytest.raises(MarketplaceApiError):
        adapter.inventory.get_inventory_item_group("a")
    with pytest.raises(MarketplaceApiError) as info:
        adapter.inventory.get_offer("a")
    assert info.value.retryable is True
    assert info.value.errors == [{"message": "boom"}]


def test_connection_required_error_surface(fake: FakeEbay) -> None:
    adapter = EbayMarketplaceAdapter(make_settings(ebay_sandbox_client_id=""))
    with pytest.raises(ConnectionRequiredError):
        adapter.get_category_aspects("1")
    with pytest.raises(ConnectionRequiredError):
        adapter.get_seller_account()
    adapter.close()
