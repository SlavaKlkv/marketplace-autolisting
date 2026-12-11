"""Тесты `MockMarketplaceAdapter` (идемпотентность, сценарии сбоев и `CONNECTION_REQUIRED`)."""

from __future__ import annotations

from app.marketplace.base import MarketplaceAdapter, MarketplaceErrorCode, PublicationRef
from app.marketplace.mock import MockMarketplaceAdapter
from app.schemas.enums import PublicationStatus
from tests.unit.marketplace.conftest import make_draft


def test_mock_adapter_protocol_and_idempotency() -> None:
    adapter = MockMarketplaceAdapter()
    assert isinstance(adapter, MarketplaceAdapter)

    draft = make_draft()
    first = adapter.publish(draft, idempotency_key="k1", current_card_version=1)
    second = adapter.publish(draft, idempotency_key="k1", current_card_version=1)
    assert first.status == PublicationStatus.PUBLISHED
    assert first.confirmed_via_readback is True
    assert second == first
    assert adapter.publish_calls == 1

    changed = draft.model_copy(update={"title": "Другой товар"})
    conflict = adapter.publish(changed, idempotency_key="k1")
    assert conflict.status == PublicationStatus.FAILED
    assert conflict.error_code == MarketplaceErrorCode.FINGERPRINT_CONFLICT.value


def test_mock_adapter_scenarios_and_readback() -> None:
    disconnected = MockMarketplaceAdapter(connected=False)
    res_dc = disconnected.publish(make_draft(), idempotency_key="k1")
    assert res_dc.error_code == MarketplaceErrorCode.CONNECTION_REQUIRED.value

    timeout_adapter = MockMarketplaceAdapter(scenario="timeout")
    assert timeout_adapter.publish(make_draft(), idempotency_key="k2").status == PublicationStatus.UNCONFIRMED

    mismatch = MockMarketplaceAdapter(scenario="readback_mismatch")
    assert (
        mismatch.publish(make_draft(), idempotency_key="k3").error_code == MarketplaceErrorCode.READBACK_MISMATCH.value
    )

    api_err = MockMarketplaceAdapter(scenario="api_error")
    assert api_err.publish(make_draft(), idempotency_key="k4").error_code == MarketplaceErrorCode.API_ERROR.value

    ok = MockMarketplaceAdapter()
    ok.publish(make_draft(), idempotency_key="k5")
    snap = ok.get_publication(PublicationRef(sku="SKU-1"))
    assert snap.found is True and snap.status == PublicationStatus.PUBLISHED
    assert ok.get_publication(PublicationRef(sku="MISSING")).found is False
