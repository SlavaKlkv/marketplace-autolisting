"""Тесты `WooCommerceAdapter` и загрузки кредов из файла."""

from __future__ import annotations

import json
from pathlib import Path

from app.marketplace.base import ImageBlob, MarketplaceAdapter, MarketplaceErrorCode, PublicationRef
from app.marketplace.woocommerce.adapter import WooCommerceAdapter
from app.marketplace.woocommerce.client import load_credentials
from app.schemas.enums import PublicationStatus
from tests.unit.marketplace.conftest import make_draft, make_settings
from tests.unit.marketplace.fake_woocommerce import FakeWooCommerce


def test_load_credentials_from_json_file(tmp_path: Path) -> None:
    creds_file = tmp_path / "credentials.json"
    creds_file.write_text(json.dumps({"username": "admin", "app_password": "secret-pass"}), encoding="utf-8")

    settings = make_settings(
        woocommerce_username="",
        woocommerce_app_password="",
        woocommerce_credentials_file=str(creds_file),
    )
    creds = load_credentials(settings)
    assert creds is not None
    assert creds.username == "admin"
    assert creds.app_password == "secret-pass"


def test_woocommerce_adapter_create_upsert_and_readback(fake_wc: FakeWooCommerce) -> None:
    adapter = WooCommerceAdapter(make_settings())
    assert isinstance(adapter, MarketplaceAdapter)
    try:
        status = adapter.connection_status()
        assert status["connected"] is True
        assert status["credentials"] is True

        images = [ImageBlob(filename="photo.jpg", content=b"jpeg-bytes", mime_type="image/jpeg")]
        res1 = adapter.publish(make_draft(), idempotency_key="k1", current_card_version=1, images=images)
        assert res1.status == PublicationStatus.PUBLISHED
        assert res1.confirmed_via_readback is True
        assert res1.listing_id is not None
        assert res1.listing_url == "http://localhost:8081/product/sku-1/"
        assert res1.admin_url == f"http://localhost:8081/wp-admin/post.php?post={res1.listing_id}&action=edit"
        assert len(res1.image_urls) == 1
        assert len(fake_wc.products) == 1

        # Повторный publish с тем же SKU обновляет существующий товар, не создаёт дубликат
        updated_draft = make_draft(title="Светильник обновлённый")
        res2 = adapter.publish(updated_draft, idempotency_key="k2", current_card_version=1, images=images)
        assert res2.status == PublicationStatus.PUBLISHED
        assert res2.listing_id == res1.listing_id
        assert len(fake_wc.products) == 1

        snap = adapter.get_publication(PublicationRef(sku="SKU-1", external_id=res1.listing_id))
        assert snap.found is True
        assert snap.status == PublicationStatus.PUBLISHED
        assert snap.listing_id == res1.listing_id
    finally:
        adapter.close()


def test_woocommerce_adapter_failure_modes(fake_wc: FakeWooCommerce) -> None:
    dc_adapter = WooCommerceAdapter(make_settings(woocommerce_username="", woocommerce_app_password=""))
    try:
        dc_res = dc_adapter.publish(make_draft(), idempotency_key="k0")
        assert dc_res.status == PublicationStatus.FAILED
        assert dc_res.error_code == MarketplaceErrorCode.CONNECTION_REQUIRED.value
        assert dc_adapter.connection_status()["connected"] is False
    finally:
        dc_adapter.close()

    adapter = WooCommerceAdapter(make_settings())
    try:
        fake_wc.timeout_on_create = True
        timeout_res = adapter.publish(make_draft(), idempotency_key="k-to")
        assert timeout_res.status == PublicationStatus.UNCONFIRMED
        assert timeout_res.error_code == MarketplaceErrorCode.PUBLISH_UNCONFIRMED.value
        fake_wc.timeout_on_create = False

        fake_wc.drop_images_on_readback = True
        images = [ImageBlob(filename="p.jpg", content=b"123", mime_type="image/jpeg")]
        mismatch = adapter.publish(make_draft(), idempotency_key="k-mm", images=images)
        assert mismatch.status == PublicationStatus.UNCONFIRMED
        assert mismatch.error_code == MarketplaceErrorCode.READBACK_MISMATCH.value
        fake_wc.drop_images_on_readback = False

        fake_wc.fail_create = True
        failed = adapter.publish(make_draft(sku="SKU-ERR"), idempotency_key="k-err")
        assert failed.status == PublicationStatus.FAILED
        assert failed.error_code == MarketplaceErrorCode.API_ERROR.value
    finally:
        adapter.close()
