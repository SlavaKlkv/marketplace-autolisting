"""Тесты сервиса публикации карточек в WooCommerce (`app.services.marketplace_publishing`)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any
from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.marketplace.woocommerce.adapter import WooCommerceAdapter
from app.models import MarketplacePublication, ProcessingJob, Product, ProductCard, ProductCardLocale, ProductMedia
from app.schemas.enums import ApprovalStatus, PublicationStatus
from app.services.marketplace_publishing import (
    check_card_readiness,
    get_job_publications,
    publish_card,
    publish_cards_bulk,
    refresh_card_publication,
)
from app.services.s3 import S3StorageService
from tests.unit.marketplace.conftest import make_settings
from tests.unit.marketplace.fake_woocommerce import FakeWooCommerce


def _create_card(
    db: Session,
    *,
    job_id: Any,
    approval_status: str = ApprovalStatus.APPROVED.value,
    title: str = "Настольная лампа",
    sku: str = "LAMP-01",
    price_amount: str = "29.99",
    price_currency: str = "USD",
    converted_rub: str | None = "2700.00",
    with_media: bool = True,
) -> ProductCard:
    product_id: Any = None
    if with_media:
        product = Product(processing_job_id=job_id, entity_role="STANDALONE_SELLABLE", title_raw=title)
        db.add(product)
        db.flush()
        product_id = product.id
        db.add(
            ProductMedia(
                processing_job_id=job_id,
                product_id=product.id,
                storage_key=f"verified/{product.id}/photo.jpg",
                content_sha256="a" * 64,
                mime_type="image/jpeg",
            )
        )

    card = ProductCard(
        card_id=uuid4(),
        version=1,
        fingerprint="fp-" + uuid4().hex[:16],
        processing_job_id=job_id,
        product_id=product_id,
        approval_status=approval_status,
        payload={
            "fields": {
                "title": title,
                "description": "Светодиодная лампа с тёплым светом.",
                "brand": "Lumia",
                "sku": sku,
                "attributes": {"Мощность": "12 Вт"},
            },
            "price": {"amount": price_amount, "currency": price_currency},
            "media": {"excluded": []},
        },
        is_latest=True,
    )
    db.add(card)
    db.flush()
    price_display = (
        {
            "original": {"amount": price_amount, "currency": price_currency},
            "converted": {"amount": converted_rub, "currency": "RUB"},
        }
        if converted_rub is not None
        else None
    )
    db.add(
        ProductCardLocale(
            product_card_id=card.id,
            locale="ru",
            title=title,
            description="Светодиодная лампа с тёплым светом.",
            is_original=True,
            fields={"price_display": price_display} if price_display else {},
        )
    )
    db.commit()
    db.refresh(card)
    return card


def test_publish_approved_card_with_fx_and_s3_image(
    db_session: Session, fake_wc: FakeWooCommerce, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(S3StorageService, "get_object_bytes", lambda _self, **_kw: b"fake-jpeg-data")

    job = ProcessingJob(workflow_status="APPROVED", max_ai_budget=Decimal("5"), ai_budget_currency="USD")
    db_session.add(job)
    db_session.commit()
    card = _create_card(db_session, job_id=job.id, sku="LAMP-100", price_currency="USD", converted_rub="2700.00")

    settings = make_settings()
    adapter = WooCommerceAdapter(settings)
    try:
        report = check_card_readiness(db_session, card.card_id, adapter, settings)
        assert report.ready is True

        result = publish_card(db_session, card.card_id, adapter, settings)
        assert result.status == PublicationStatus.PUBLISHED
        assert result.confirmed_via_readback is True
        assert result.listing_id is not None
        assert result.listing_url == "http://localhost:8081/product/lamp-100/"
        assert result.admin_url is not None and "post.php?post=" in result.admin_url
        assert len(fake_wc.media) == 1

        stored = db_session.execute(select(MarketplacePublication)).scalar_one()
        assert stored.product_card_id == card.id
        assert stored.adapter_key == "woocommerce"
        assert stored.publication_status == PublicationStatus.PUBLISHED.value
        assert card.publication_status == PublicationStatus.PUBLISHED.value

        job_pubs = get_job_publications(db_session, job.id)
        assert len(job_pubs) == 1
        assert job_pubs[0].card_id == card.card_id
        assert job_pubs[0].listing_url == result.listing_url
    finally:
        adapter.close()


def test_publish_requires_approved_and_handles_bulk_and_refresh(
    db_session: Session, fake_wc: FakeWooCommerce, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(S3StorageService, "get_object_bytes", lambda _self, **_kw: b"fake-jpeg-data")

    job = ProcessingJob(workflow_status="APPROVED", max_ai_budget=Decimal("5"), ai_budget_currency="USD")
    db_session.add(job)
    db_session.commit()
    ok_card = _create_card(db_session, job_id=job.id, sku="BULK-1", with_media=False)
    pending_card = _create_card(
        db_session,
        job_id=job.id,
        sku="BULK-2",
        approval_status=ApprovalStatus.PENDING.value,
        with_media=False,
    )

    settings = make_settings()
    adapter = WooCommerceAdapter(settings)
    try:
        bulk = publish_cards_bulk(db_session, [ok_card.card_id, pending_card.card_id], adapter, settings)
        assert bulk.total == 2
        assert bulk.published == 1
        assert bulk.failed == 1
        assert bulk.unconfirmed == 0
        assert bulk.results[1].error_code == "CARD_NOT_APPROVED"

        row = db_session.execute(select(MarketplacePublication)).scalar_one()
        row.publication_status = PublicationStatus.UNCONFIRMED.value
        db_session.commit()

        refreshed = refresh_card_publication(db_session, ok_card.card_id, adapter)
        assert refreshed.status == PublicationStatus.PUBLISHED
        assert refreshed.confirmed_via_readback is True
        assert refreshed.listing_id == str(next(iter(fake_wc.products)))
    finally:
        adapter.close()


def test_publish_without_credentials_returns_connection_required(db_session: Session, fake_wc: FakeWooCommerce) -> None:
    job = ProcessingJob(workflow_status="APPROVED", max_ai_budget=Decimal("5"), ai_budget_currency="USD")
    db_session.add(job)
    db_session.commit()
    card = _create_card(db_session, job_id=job.id, with_media=False)

    settings = make_settings(woocommerce_username="", woocommerce_app_password="")
    adapter = WooCommerceAdapter(settings)
    try:
        result = publish_card(db_session, card.card_id, adapter, settings)
        assert result.status == PublicationStatus.FAILED
        assert result.error_code == "CONNECTION_REQUIRED"
        assert fake_wc.calls == []
    finally:
        adapter.close()
