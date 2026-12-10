"""Общие фикстуры тестов WooCommerce и контракта `MarketplaceAdapter`."""

from __future__ import annotations

from collections.abc import Iterator
from decimal import Decimal
from typing import Any
import warnings

import pytest
import respx
from sqlalchemy import create_engine
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.exc import SAWarning
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.config import Settings
from app.marketplace.base import ListingDraft, compute_fingerprint
from app.models import Base
from tests.unit.marketplace.fake_woocommerce import FakeWooCommerce


@compiles(JSONB, "sqlite")
def _jsonb_as_json(_type: Any, _compiler: Any, **_kw: Any) -> str:
    return "JSON"


@pytest.fixture(autouse=True)
def _ignore_sqlite_decimal_warning() -> Iterator[None]:
    with warnings.catch_warnings():
        warnings.filterwarnings("ignore", message=".*does \\*not\\* support Decimal.*", category=SAWarning)
        yield


def make_settings(**overrides: Any) -> Settings:
    """Настройки WooCommerce без `.env`; по умолчанию заданы тестовые креды."""
    values: dict[str, Any] = {
        "woocommerce_base_url": "http://woocommerce",
        "woocommerce_public_url": "http://localhost:8081",
        "woocommerce_username": "admin",
        "woocommerce_app_password": "app-password",
        "woocommerce_credentials_file": "/nonexistent/credentials.json",
        "woocommerce_currency": "RUB",
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)  # type: ignore[call-arg]


def approved(draft: ListingDraft) -> ListingDraft:
    """Проставляет согласованный fingerprint."""
    return draft.model_copy(update={"approved_fingerprint": compute_fingerprint(draft)})


def make_draft(**overrides: Any) -> ListingDraft:
    """Валидный черновик товара для WooCommerce."""
    values: dict[str, Any] = {
        "sku": "SKU-1",
        "title": "Светильник настольный",
        "description": "Описание товара для витрины",
        "brand": "Acme",
        "attributes": {"Цвет": "чёрный"},
        "price": Decimal("1990.00"),
        "price_confirmed": True,
        "currency": "RUB",
        "quantity": 3,
        "image_urls": ["/api/v1/cards/c1/media/m1/content"],
    }
    values.update(overrides)
    return approved(ListingDraft(**values))


@pytest.fixture
def router() -> Iterator[respx.MockRouter]:
    """Изолированный `respx`-роутер (реальная сеть запрещена)."""
    with respx.mock(assert_all_called=False, assert_all_mocked=True) as mock:
        yield mock


@pytest.fixture
def fake_wc(router: respx.MockRouter) -> FakeWooCommerce:
    """Установленный fake WooCommerce на `http://woocommerce`."""
    return FakeWooCommerce().install(router)


@pytest.fixture
def db_session() -> Iterator[Session]:
    """Чистая SQLite in-memory БД со схемой ORM."""
    engine = create_engine(
        "sqlite+pysqlite:///:memory:", poolclass=StaticPool, connect_args={"check_same_thread": False}
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(engine, expire_on_commit=False)
    with factory() as db:
        yield db
    engine.dispose()
