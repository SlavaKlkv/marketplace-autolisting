"""HTTP-эндпоинты /api/v1/marketplace/ebay (Sandbox, httpx замокан)."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

from fastapi.testclient import TestClient
import pytest
import respx

from app.config import Settings, get_settings
from app.main import create_app
from tests.unit.stage7.conftest import make_draft, make_settings, make_variation_draft
from tests.unit.stage7.fake_ebay import FakeEbay

BASE = "/api/v1/marketplace/ebay"


@pytest.fixture
def make_client(fake: FakeEbay) -> Iterator[Any]:
    del fake
    app = create_app()

    def build(settings: Settings) -> TestClient:
        app.dependency_overrides[get_settings] = lambda: settings
        return TestClient(app, raise_server_exceptions=False)

    yield build
    app.dependency_overrides.clear()


def test_status_without_secrets(make_client: Any) -> None:
    client = make_client(make_settings())
    body = client.get(f"{BASE}/status").json()

    assert body["connected"] is True and body["environment"] == "sandbox"
    assert body["host"] == "https://api.sandbox.ebay.com"
    assert "secret" not in str(body).lower() and "refresh-token" not in str(body)


def test_status_disconnected_and_production(make_client: Any) -> None:
    body = (
        make_client(make_settings(ebay_sandbox_client_id="", ebay_sandbox_client_secret=""))
        .get(f"{BASE}/status")
        .json()
    )
    assert body["connected"] is False and body["application_credentials"] is False
    prod = make_client(make_settings(ebay_env="production")).get(f"{BASE}/status").json()
    assert prod["connected"] is False and prod["environment"] == "production"


def test_readiness_endpoint(make_client: Any) -> None:
    client = make_client(make_settings())
    response = client.post(f"{BASE}/readiness", json={"draft": make_draft().model_dump(mode="json")})

    assert response.status_code == 200
    assert response.json()["ready"] is True and response.json()["checked_remote"] is True


def test_readiness_without_keys_is_blocking_report(make_client: Any) -> None:
    client = make_client(make_settings(ebay_sandbox_client_id="", ebay_sandbox_client_secret=""))
    body = client.post(f"{BASE}/readiness", json={"draft": make_draft().model_dump(mode="json")}).json()

    assert body["ready"] is False
    assert "CONNECTION_REQUIRED" in {issue["code"] for issue in body["issues"]}


def test_publish_endpoint_single_and_variation(make_client: Any, fake: FakeEbay) -> None:
    client = make_client(make_settings())
    single = client.post(
        f"{BASE}/publish", json={"draft": make_draft().model_dump(mode="json"), "idempotency_key": "k1"}
    )
    assert single.status_code == 200
    assert single.json()["status"] == "PUBLISHED" and single.json()["confirmed_via_readback"] is True

    group = client.post(
        f"{BASE}/publish", json={"draft": make_variation_draft().model_dump(mode="json"), "idempotency_key": "k2"}
    )
    assert group.json()["inventory_item_group_key"] == "GROUP-1"
    assert group.json()["listing_id"]


def test_publish_endpoint_connection_required_is_409(make_client: Any, fake: FakeEbay) -> None:
    client = make_client(make_settings(ebay_sandbox_refresh_token=""))
    response = client.post(
        f"{BASE}/publish", json={"draft": make_draft().model_dump(mode="json"), "idempotency_key": "k1"}
    )

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "CONNECTION_REQUIRED"
    assert fake.calls == []


def test_publish_endpoint_conflict_returns_failed_result(make_client: Any) -> None:
    client = make_client(make_settings())
    draft = make_draft().model_copy(update={"title": "changed"})
    body = client.post(
        f"{BASE}/publish",
        json={"draft": draft.model_dump(mode="json"), "idempotency_key": "k1", "current_card_version": 1},
    ).json()

    assert body["status"] == "FAILED" and body["error_code"] == "FINGERPRINT_CONFLICT"


def test_publish_validation_error(make_client: Any) -> None:
    client = make_client(make_settings())
    response = client.post(
        f"{BASE}/publish", json={"draft": make_draft().model_dump(mode="json"), "idempotency_key": ""}
    )
    assert response.status_code == 422


def test_production_env_is_blocked_on_every_action(make_client: Any, fake: FakeEbay) -> None:
    client = make_client(make_settings(ebay_env="production"))
    payload = {"draft": make_draft().model_dump(mode="json"), "idempotency_key": "k"}

    for response in (
        client.post(f"{BASE}/publish", json=payload),
        client.post(f"{BASE}/readiness", json={"draft": payload["draft"]}),
        client.get(f"{BASE}/publications", params={"sku": "SKU-1"}),
        client.get(f"{BASE}/consent-url"),
    ):
        assert response.status_code == 403
        assert response.json()["error"]["code"] == "PRODUCTION_HOST_BLOCKED"
    assert fake.calls == []


def test_publications_readback_endpoint(make_client: Any) -> None:
    client = make_client(make_settings())
    client.post(f"{BASE}/publish", json={"draft": make_draft().model_dump(mode="json"), "idempotency_key": "k1"})

    found = client.get(f"{BASE}/publications", params={"sku": "SKU-1"}).json()
    assert found["found"] is True and found["status"] == "PUBLISHED"
    missing = client.get(f"{BASE}/publications", params={"sku": "ZZZ"}).json()
    assert missing["found"] is False
    group_missing = client.get(f"{BASE}/publications", params={"group_key": "G"}).json()
    assert group_missing["status"] == "NOT_SUBMITTED"


def test_consent_url_endpoint(make_client: Any) -> None:
    ok = make_client(make_settings()).get(f"{BASE}/consent-url").json()
    assert ok["url"].startswith("https://auth.sandbox.ebay.com/oauth2/authorize?") and ok["state"]
    no_keys = make_client(make_settings(ebay_sandbox_redirect_uri="")).get(f"{BASE}/consent-url")
    assert no_keys.status_code == 409


def test_every_outgoing_request_is_sandbox(make_client: Any, router: respx.MockRouter) -> None:
    client = make_client(make_settings())
    client.post(f"{BASE}/publish", json={"draft": make_draft().model_dump(mode="json"), "idempotency_key": "k1"})
    hosts = {call.request.url.host for route in router.routes for call in route.calls}
    assert hosts <= {"api.sandbox.ebay.com", "apim.sandbox.ebay.com", "cdn.example.com"}
