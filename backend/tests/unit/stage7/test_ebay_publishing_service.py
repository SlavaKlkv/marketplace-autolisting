"""Unit-тесты сервиса и HTTP-эндпоинтов публикации карточек в eBay Sandbox."""

from __future__ import annotations

from collections.abc import Iterator
from decimal import Decimal
from typing import Any
from uuid import uuid4
import warnings

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.exc import SAWarning
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.config import Settings, get_settings
from app.deps import get_sync_session
from app.main import create_app
from app.marketplace.ebay.adapter import EbayMarketplaceAdapter
from app.models import Base, MarketplacePublication, ProcessingJob, ProductCard, ProductCardLocale
from app.schemas.enums import ApprovalStatus, PublicationStatus
from app.services.ebay_publishing import (
    build_sandbox_listing_url,
    check_card_readiness,
    get_job_publications,
    publish_card_to_ebay,
    publish_cards_bulk,
    refresh_card_publication,
)
from tests.unit.stage7.conftest import CDN, make_settings
from tests.unit.stage7.fake_ebay import FakeEbay


@compiles(JSONB, "sqlite")
def _jsonb_as_json(_type: Any, _compiler: Any, **_kw: Any) -> str:
    return "JSON"


@pytest.fixture(autouse=True)
def _ignore_sqlite_decimal_warning() -> Iterator[None]:
    with warnings.catch_warnings():
        warnings.filterwarnings("ignore", message=".*does \\*not\\* support Decimal.*", category=SAWarning)
        yield


@pytest.fixture
def db_session() -> Iterator[Session]:
    engine = create_engine(
        "sqlite+pysqlite:///:memory:", poolclass=StaticPool, connect_args={"check_same_thread": False}
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(engine, expire_on_commit=False)
    with factory() as db:
        yield db
    engine.dispose()


def _create_card(
    db: Session,
    *,
    job_id: Any,
    approval_status: str = ApprovalStatus.APPROVED.value,
    title: str = "Test phone",
    sku: str = "SKU-100",
    price_amount: str = "29.99",
    include_image: bool = True,
) -> ProductCard:
    card_id = uuid4()
    payload: dict[str, Any] = {
        "fields": {
            "title": title,
            "description": "Подробное описание товара для eBay Sandbox.",
            "brand": "Acme",
            "sku": sku,
        },
        "price": {"amount": price_amount, "currency": "USD"},
        "marketplace": {
            "ebay": {
                "category_id": "9355",
                "condition": "NEW",
            }
        },
        "media": {
            "external_urls": [f"{CDN}/1.jpg"] if include_image else [],
            "excluded": [],
        },
    }
    card = ProductCard(
        card_id=card_id,
        version=1,
        fingerprint="fp-" + uuid4().hex[:16],
        processing_job_id=job_id,
        approval_status=approval_status,
        category_code="9355",
        payload=payload,
        is_latest=True,
    )
    db.add(card)
    db.flush()
    db.add(
        ProductCardLocale(
            product_card_id=card.id,
            locale="en",
            title=title,
            description="Detailed English description for eBay Sandbox.",
            is_original=False,
        )
    )
    db.commit()
    db.refresh(card)
    return card


def test_publish_approved_card_persists_and_returns_listing_url(db_session: Session, fake: FakeEbay) -> None:
    del fake
    job = ProcessingJob(workflow_status="APPROVED", max_ai_budget=Decimal("5"), ai_budget_currency="USD")
    db_session.add(job)
    db_session.commit()
    card = _create_card(db_session, job_id=job.id, sku="SKU-OK-1")

    settings = make_settings()
    adapter = EbayMarketplaceAdapter(settings)
    try:
        readiness = check_card_readiness(db_session, card.card_id, adapter, settings)
        assert readiness.ready is True

        result = publish_card_to_ebay(db_session, card.card_id, adapter, settings)
        assert result.status == PublicationStatus.PUBLISHED
        assert result.confirmed_via_readback is True
        assert result.listing_id is not None
        assert result.listing_url == build_sandbox_listing_url(result.listing_id)
        assert result.sku == "SKU-OK-1"

        stored = db_session.execute(select(MarketplacePublication)).scalar_one()
        assert stored.product_card_id == card.id
        assert stored.external_listing_id == result.listing_id
        assert stored.publication_status == PublicationStatus.PUBLISHED.value
        assert card.publication_status == PublicationStatus.PUBLISHED.value

        job_pubs = get_job_publications(db_session, job.id)
        assert len(job_pubs) == 1
        assert job_pubs[0].card_id == card.card_id
        assert job_pubs[0].listing_url == result.listing_url
    finally:
        adapter.close()


def test_publish_requires_approved_status(db_session: Session, fake: FakeEbay) -> None:
    del fake
    job = ProcessingJob(workflow_status="READY_FOR_REVIEW", max_ai_budget=Decimal("5"), ai_budget_currency="USD")
    db_session.add(job)
    db_session.commit()
    card = _create_card(db_session, job_id=job.id, approval_status=ApprovalStatus.PENDING.value)

    settings = make_settings()
    adapter = EbayMarketplaceAdapter(settings)
    try:
        result = publish_card_to_ebay(db_session, card.card_id, adapter, settings)
        assert result.status == PublicationStatus.FAILED
        assert result.error_code == "CARD_NOT_APPROVED"
        assert db_session.execute(select(MarketplacePublication)).first() is None
    finally:
        adapter.close()


def test_publish_without_credentials_returns_connection_required(db_session: Session, fake: FakeEbay) -> None:
    job = ProcessingJob(workflow_status="APPROVED", max_ai_budget=Decimal("5"), ai_budget_currency="USD")
    db_session.add(job)
    db_session.commit()
    card = _create_card(db_session, job_id=job.id)

    settings = make_settings(ebay_sandbox_refresh_token="")
    adapter = EbayMarketplaceAdapter(settings)
    try:
        result = publish_card_to_ebay(db_session, card.card_id, adapter, settings)
        assert result.status == PublicationStatus.FAILED
        assert result.error_code == "CONNECTION_REQUIRED"
        assert fake.calls == []
    finally:
        adapter.close()


def test_bulk_publish_and_refresh_readback(db_session: Session, fake: FakeEbay) -> None:
    job = ProcessingJob(workflow_status="APPROVED", max_ai_budget=Decimal("5"), ai_budget_currency="USD")
    db_session.add(job)
    db_session.commit()
    ok_card = _create_card(db_session, job_id=job.id, sku="SKU-BULK-1")
    pending_card = _create_card(
        db_session, job_id=job.id, sku="SKU-BULK-2", approval_status=ApprovalStatus.PENDING.value
    )

    settings = make_settings()
    adapter = EbayMarketplaceAdapter(settings)
    try:
        bulk = publish_cards_bulk(db_session, [ok_card.card_id, pending_card.card_id], adapter, settings)
        assert bulk.total == 2
        assert bulk.published == 1
        assert bulk.failed == 1
        assert bulk.unconfirmed == 0

        # Симулируем UNCONFIRMED в БД и проверяем восстановление через refresh_card_publication
        row = db_session.execute(select(MarketplacePublication)).scalar_one()
        row.publication_status = PublicationStatus.UNCONFIRMED.value
        db_session.commit()

        refreshed = refresh_card_publication(db_session, ok_card.card_id, adapter)
        assert refreshed.status == PublicationStatus.PUBLISHED
        assert refreshed.confirmed_via_readback is True
        assert refreshed.listing_id == fake.offers[next(iter(fake.offers))]["listing"]["listingId"]
    finally:
        adapter.close()


def test_marketplace_card_http_endpoints(db_session: Session, fake: FakeEbay) -> None:
    del fake
    job = ProcessingJob(workflow_status="APPROVED", max_ai_budget=Decimal("5"), ai_budget_currency="USD")
    db_session.add(job)
    db_session.commit()
    card = _create_card(db_session, job_id=job.id, sku="SKU-HTTP-1")

    settings: Settings = make_settings()
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_sync_session] = lambda: db_session

    try:
        client = TestClient(app, raise_server_exceptions=False)
        readiness_resp = client.post(f"/api/v1/marketplace/ebay/cards/{card.card_id}/readiness")
        assert readiness_resp.status_code == 200
        assert readiness_resp.json()["ready"] is True

        pub_resp = client.post(f"/api/v1/marketplace/ebay/cards/{card.card_id}/publish")
        assert pub_resp.status_code == 200
        pub_body = pub_resp.json()
        assert pub_body["status"] == "PUBLISHED"
        assert pub_body["listing_url"].startswith("https://www.sandbox.ebay.com/itm/")

        list_resp = client.get(f"/api/v1/marketplace/ebay/jobs/{job.id}/publications")
        assert list_resp.status_code == 200
        assert len(list_resp.json()) == 1

        bulk_resp = client.post(
            "/api/v1/marketplace/ebay/cards/publish-bulk",
            json={"card_ids": [str(card.card_id)]},
        )
        assert bulk_resp.status_code == 200
        assert bulk_resp.json()["published"] == 1

        refresh_resp = client.post(f"/api/v1/marketplace/ebay/cards/{card.card_id}/refresh")
        assert refresh_resp.status_code == 200
        assert refresh_resp.json()["status"] == "PUBLISHED"
    finally:
        app.dependency_overrides.clear()
