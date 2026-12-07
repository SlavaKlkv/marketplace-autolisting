"""Общие фикстуры Этапа 7: настройки без реальных ключей, fake Sandbox, фабрики черновиков."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import pytest
import respx

from app.config import Settings
from app.marketplace.base import ListingDraft, ListingPolicies, ListingVariant, compute_fingerprint
from app.marketplace.ebay.adapter import EbayMarketplaceAdapter, reset_shared_state
from app.marketplace.ebay.rate_limit import EbayRateLimiter
from tests.unit.stage7.fake_ebay import FakeEbay

NOW = datetime(2026, 12, 7, 12, 0, tzinfo=UTC)
CDN = "https://cdn.example.com/img"


def make_settings(**overrides: Any) -> Settings:
    """Настройки без `.env`; по умолчанию подключение полностью сконфигурировано."""
    values: dict[str, Any] = {
        "ebay_env": "sandbox",
        "ebay_sandbox_client_id": "client-id",
        "ebay_sandbox_client_secret": "client-secret",
        "ebay_sandbox_refresh_token": "refresh-token",
        "ebay_sandbox_redirect_uri": "RuName-test",
        "ebay_sandbox_marketplace_id": "EBAY_US",
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)  # type: ignore[call-arg]


def approved(draft: ListingDraft) -> ListingDraft:
    """Проставляет согласованный fingerprint (как после approve карточки)."""
    return draft.model_copy(update={"approved_fingerprint": compute_fingerprint(draft)})


def make_draft(**overrides: Any) -> ListingDraft:
    """Валидный single-SKU черновик."""
    values: dict[str, Any] = {
        "sku": "SKU-1",
        "title": "Test phone",
        "description": "Описание товара",
        "category_id": "9355",
        "condition": "NEW",
        "brand": "Acme",
        "aspects": {"Brand": ["Acme"]},
        "price": Decimal("19.99"),
        "price_confirmed": True,
        "currency": "USD",
        "quantity": 3,
        "image_urls": [f"{CDN}/1.jpg", f"{CDN}/2.jpg"],
        "policies": ListingPolicies(fulfillment_policy_id="F1", payment_policy_id="P1", return_policy_id="R1"),
        "merchant_location_key": "LOC1",
    }
    values.update(overrides)
    return approved(ListingDraft(**values))


def make_variation_draft(**overrides: Any) -> ListingDraft:
    """Валидный вариативный черновик (Color: Red/Blue)."""
    variants = [
        ListingVariant(
            sku="SKU-RED", aspects={"Color": ["Red"]}, price=Decimal("20.00"), price_confirmed=True, quantity=2
        ),
        ListingVariant(
            sku="SKU-BLUE", aspects={"Color": ["Blue"]}, price=Decimal("21.00"), price_confirmed=True, quantity=4
        ),
    ]
    values: dict[str, Any] = {
        "sku": "GROUP-1",
        "price": None,
        "price_confirmed": False,
        "quantity": 0,
        "variants": variants,
        "varies_by": ["Color"],
        "aspects_image_varies_by": ["Color"],
    }
    values.update(overrides)
    return make_draft(**values)


@pytest.fixture(autouse=True)
def _reset_shared() -> Iterator[None]:
    reset_shared_state()
    yield
    reset_shared_state()


@pytest.fixture
def router() -> Iterator[respx.MockRouter]:
    """respx-роутер: любой немокнутый запрос падает (реальная сеть недоступна)."""
    with respx.mock(assert_all_called=False, assert_all_mocked=True) as mock:
        yield mock


@pytest.fixture
def fake(router: respx.MockRouter) -> FakeEbay:
    """Fake Sandbox + доступные изображения на cdn.example.com."""
    ebay = FakeEbay().install(router)
    router.route(host="cdn.example.com").mock(side_effect=ebay.handle_cdn)
    return ebay


class _Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += seconds


@pytest.fixture
def clock() -> _Clock:
    return _Clock()


@pytest.fixture
def adapter(fake: FakeEbay) -> Iterator[EbayMarketplaceAdapter]:
    """Адаптер с лимитером на детерминированных часах и фиксированным «сейчас»."""
    del fake
    clk = _Clock()
    limiter = EbayRateLimiter(clock=clk, sleeper=clk.sleep)
    instance = EbayMarketplaceAdapter(make_settings(), limiter=limiter, clock=lambda: NOW)
    yield instance
    instance.close()
