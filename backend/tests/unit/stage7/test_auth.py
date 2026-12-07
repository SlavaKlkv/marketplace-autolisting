"""OAuth eBay и защита от production-хоста."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
import respx

from app.marketplace.base import (
    ConnectionRequiredError,
    MarketplaceApiError,
    MarketplaceTimeoutError,
    ProductionHostBlockedError,
)
from app.marketplace.ebay.adapter import EbayMarketplaceAdapter, build_ebay_adapter
from app.marketplace.ebay.auth import (
    SANDBOX_API_BASE,
    EbayAuthError,
    EbayTokenProvider,
    assert_sandbox_environment,
    assert_sandbox_url,
)
from tests.unit.stage7.conftest import make_settings
from tests.unit.stage7.fake_ebay import FakeEbay

TOKEN_URL = f"{SANDBOX_API_BASE}/identity/v1/oauth2/token"


def provider(client: httpx.Client, clock: Callable[[], float] | None = None, **kwargs: Any) -> EbayTokenProvider:
    values: dict[str, Any] = {
        "client_id": "cid",
        "client_secret": "sec",
        "refresh_token": "rt",
        "redirect_uri": "RuName",
        "http_client": client,
    }
    values.update(kwargs)
    if clock is not None:
        values["clock"] = clock
    return EbayTokenProvider(**values)


def test_client_credentials_token_cached_and_refreshed_after_expiry(router: respx.MockRouter) -> None:
    now = [0.0]
    route = router.post(TOKEN_URL).respond(200, json={"access_token": "app-1", "expires_in": 3600})
    with httpx.Client() as client:
        tokens = provider(client, clock=lambda: now[0])
        assert tokens.get_application_token() == "app-1"
        assert tokens.get_application_token() == "app-1"
        assert route.call_count == 1
        sent = route.calls.last.request
        assert sent.headers["Authorization"].startswith("Basic ")
        assert b"grant_type=client_credentials" in sent.content
        now[0] = 3600.0  # токен истёк (с учётом запаса)
        tokens.get_application_token()
        assert route.call_count == 2


def test_refresh_token_grant_sends_scopes(router: respx.MockRouter) -> None:
    route = router.post(TOKEN_URL).respond(200, json={"access_token": "user-1", "expires_in": 7200})
    with httpx.Client() as client:
        assert provider(client).get_user_token() == "user-1"
    body = parse_qs(route.calls.last.request.content.decode())
    assert body["grant_type"] == ["refresh_token"]
    assert body["refresh_token"] == ["rt"]
    assert "sell.inventory" in body["scope"][0]


def test_invalidate_forces_new_token(router: respx.MockRouter) -> None:
    route = router.post(TOKEN_URL).respond(200, json={"access_token": "t", "expires_in": 7200})
    with httpx.Client() as client:
        tokens = provider(client)
        tokens.get_user_token()
        tokens.invalidate("user")
        tokens.get_user_token()
    assert route.call_count == 2


def test_missing_keys_raise_connection_required() -> None:
    with httpx.Client() as client:
        empty = provider(client, client_id="", client_secret="", refresh_token="")
        with pytest.raises(ConnectionRequiredError) as info:
            empty.get_application_token()
        assert info.value.code == "CONNECTION_REQUIRED"
        assert info.value.http_status == 409
        no_user = provider(client, refresh_token="")
        assert no_user.has_application_credentials and not no_user.has_user_authorization
        with pytest.raises(ConnectionRequiredError):
            no_user.get_user_token()
        with pytest.raises(ConnectionRequiredError):
            provider(client, redirect_uri="").exchange_authorization_code("code")
        with pytest.raises(ConnectionRequiredError):
            provider(client, redirect_uri="").build_consent_url(state="s")


@pytest.mark.parametrize(
    ("effect", "expected", "request_sent"),
    [
        (httpx.Response(401, json={"error": "invalid_client"}), EbayAuthError, None),
        (httpx.Response(503), MarketplaceApiError, None),
        (httpx.Response(200, json={"nope": 1}), EbayAuthError, None),
        (httpx.ReadTimeout("t"), MarketplaceTimeoutError, True),
        (httpx.ConnectError("down"), MarketplaceTimeoutError, False),
    ],
)
def test_token_errors_are_classified(
    router: respx.MockRouter, effect: httpx.Response | Exception, expected: type[Exception], request_sent: bool | None
) -> None:
    router.post(TOKEN_URL).mock(side_effect=[effect])
    with httpx.Client() as client, pytest.raises(expected) as info:
        provider(client).get_application_token()
    if request_sent is not None:
        assert info.value.request_sent is request_sent  # type: ignore[attr-defined]
    if expected is EbayAuthError:
        assert info.value.category.value == "AUTH_CONFIG"  # type: ignore[attr-defined]


def test_exchange_authorization_code(router: respx.MockRouter) -> None:
    route = router.post(TOKEN_URL).respond(
        200, json={"access_token": "a", "refresh_token": "r", "expires_in": 7200, "refresh_token_expires_in": 100}
    )
    with httpx.Client() as client:
        payload = provider(client).exchange_authorization_code("auth-code")
    assert payload["refresh_token"] == "r"
    body = parse_qs(route.calls.last.request.content.decode())
    assert body["grant_type"] == ["authorization_code"]
    assert body["redirect_uri"] == ["RuName"]


def test_consent_url_points_to_sandbox_auth() -> None:
    with httpx.Client() as client:
        url = provider(client).build_consent_url(state="xyz")
    parts = urlsplit(url)
    assert parts.hostname == "auth.sandbox.ebay.com"
    assert parse_qs(parts.query)["state"] == ["xyz"]
    assert parse_qs(parts.query)["client_id"] == ["cid"]


@pytest.mark.parametrize(
    "url",
    [
        "https://api.ebay.com/sell/inventory/v1/offer",
        "https://apiz.ebay.com/x",
        "https://apim.ebay.com/commerce/media/v1_beta/image",
        "http://api.sandbox.ebay.com/x",
        "https://api.sandbox.ebay.com.evil.com/x",
        "https://user:pw@api.sandbox.ebay.com/x",
        "https://evil.com/.sandbox.ebay.com",
        "https://sandbox.ebay.com/x",
        "not a url",
    ],
)
def test_production_and_foreign_hosts_are_blocked(url: str) -> None:
    with pytest.raises(ProductionHostBlockedError) as info:
        assert_sandbox_url(url)
    assert info.value.code == "PRODUCTION_HOST_BLOCKED"


@pytest.mark.parametrize(
    "url",
    ["https://api.sandbox.ebay.com/a", "https://apim.sandbox.ebay.com/b", "https://auth.sandbox.ebay.com/c"],
)
def test_sandbox_hosts_allowed(url: str) -> None:
    assert assert_sandbox_url(url) == url


def test_production_env_blocks_adapter_creation_and_factory() -> None:
    settings = make_settings(ebay_env="production")
    with pytest.raises(ProductionHostBlockedError):
        assert_sandbox_environment(settings)
    with pytest.raises(ProductionHostBlockedError):
        EbayMarketplaceAdapter(settings)
    with pytest.raises(ProductionHostBlockedError):
        build_ebay_adapter(settings)
    with httpx.Client() as client, pytest.raises(ProductionHostBlockedError):
        EbayTokenProvider.from_settings(settings, client)


def test_http_layer_never_sends_to_production_host(adapter: EbayMarketplaceAdapter, fake: FakeEbay) -> None:
    """Даже при подмене базового URL запрос к production-хосту не уходит."""
    from app.marketplace.ebay import http as http_module

    original = dict(http_module._BASES)
    http_module._BASES["api"] = "https://api.ebay.com"  # type: ignore[index]
    try:
        with pytest.raises(ProductionHostBlockedError):
            adapter.http.request("GET", "/sell/account/v1/privilege")
    finally:
        http_module._BASES.update(original)  # type: ignore[attr-defined]
    assert fake.calls == []


def test_all_adapter_requests_target_sandbox(
    adapter: EbayMarketplaceAdapter, fake: FakeEbay, router: respx.MockRouter
) -> None:
    from tests.unit.stage7.conftest import make_draft

    adapter.publish(make_draft(), idempotency_key="k")
    hosts = {call.request.url.host for route in router.routes for call in route.calls}
    assert hosts <= {"api.sandbox.ebay.com", "apim.sandbox.ebay.com", "cdn.example.com"}
