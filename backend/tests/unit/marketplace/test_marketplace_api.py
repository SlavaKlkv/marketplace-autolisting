"""HTTP-эндпоинты `/api/v1/marketplace/woocommerce`."""

from __future__ import annotations

from collections.abc import Iterator
from decimal import Decimal
from typing import Any
from uuid import uuid4

from fastapi.testclient import TestClient
import pytest
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.deps import get_sync_session
from app.main import create_app
from app.models import ProcessingJob, ProductCard, ProductCardLocale
from app.schemas.enums import ApprovalStatus
from tests.unit.marketplace.conftest import make_settings
from tests.unit.marketplace.fake_woocommerce import FakeWooCommerce

BASE = "/api/v1/marketplace/woocommerce"


@pytest.fixture
def make_client(fake_wc: FakeWooCommerce, db_session: Session) -> Iterator[Any]:
    del fake_wc
    app = create_app()

    def build(settings: Settings) -> TestClient:
        app.dependency_overrides[get_settings] = lambda: settings
        app.dependency_overrides[get_sync_session] = lambda: db_session
        return TestClient(app, raise_server_exceptions=False)

    yield build
    app.dependency_overrides.clear()


def test_status_connected_and_disconnected(make_client: Any, fake_wc: FakeWooCommerce) -> None:
    ok = make_client(make_settings()).get(f"{BASE}/status")
    assert ok.status_code == 200
    body = ok.json()
    assert body["provider"] == "woocommerce"
    assert body["connected"] is True
    assert body["credentials"] is True
    assert body["store_url"] == "http://localhost:8081"
    assert "app-password" not in str(body)

    fake_wc.fail_status = True
    down = make_client(make_settings()).get(f"{BASE}/status").json()
    assert down["connected"] is False and down["credentials"] is True

    no_creds = (
        make_client(make_settings(woocommerce_username="", woocommerce_app_password="")).get(f"{BASE}/status").json()
    )
    assert no_creds["connected"] is False and no_creds["credentials"] is False


def test_woocommerce_card_http_endpoints(make_client: Any, db_session: Session) -> None:
    job = ProcessingJob(workflow_status="APPROVED", max_ai_budget=Decimal("5"), ai_budget_currency="USD")
    db_session.add(job)
    db_session.commit()

    card = ProductCard(
        card_id=uuid4(),
        version=1,
        fingerprint="fp-" + uuid4().hex[:16],
        processing_job_id=job.id,
        approval_status=ApprovalStatus.APPROVED.value,
        payload={
            "fields": {"title": "Товар для WC", "description": "Описание", "sku": "WC-HTTP-1"},
            "price": {"amount": "1500.00", "currency": "RUB"},
        },
        is_latest=True,
    )
    db_session.add(card)
    db_session.flush()
    db_session.add(
        ProductCardLocale(
            product_card_id=card.id,
            locale="ru",
            title="Товар для WC",
            description="Описание",
            is_original=True,
        )
    )
    db_session.commit()

    client = make_client(make_settings())

    readiness = client.post(f"{BASE}/cards/{card.card_id}/readiness")
    assert readiness.status_code == 200
    assert readiness.json()["ready"] is True

    published = client.post(f"{BASE}/cards/{card.card_id}/publish")
    assert published.status_code == 200
    pub_body = published.json()
    assert pub_body["status"] == "PUBLISHED"
    assert pub_body["listing_url"] == "http://localhost:8081/product/wc-http-1/"

    listed = client.get(f"{BASE}/jobs/{job.id}/publications")
    assert listed.status_code == 200
    assert len(listed.json()) == 1

    bulk = client.post(f"{BASE}/cards/publish-bulk", json={"card_ids": [str(card.card_id)]})
    assert bulk.status_code == 200
    assert bulk.json()["published"] == 1

    refreshed = client.post(f"{BASE}/cards/{card.card_id}/refresh")
    assert refreshed.status_code == 200
    assert refreshed.json()["status"] == "PUBLISHED"
