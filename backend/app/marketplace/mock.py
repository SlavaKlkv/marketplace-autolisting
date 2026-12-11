"""`MockMarketplaceAdapter` — детерминированный адаптер ТОЛЬКО для unit-тестов."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, Literal

from app.marketplace.base import (
    ImageBlob,
    ListingDraft,
    MarketplaceErrorCode,
    PublicationRef,
    PublicationSnapshot,
    PublishResult,
    ReadinessReport,
    compute_fingerprint,
)
from app.marketplace.readiness import check_readiness
from app.schemas.enums import PublicationStatus

MockScenario = Literal["ok", "timeout", "readback_mismatch", "api_error"]


class MockMarketplaceAdapter:
    """In-memory адаптер: хранит публикации по SKU и имитирует сбои для тестов."""

    marketplace_code = "mock"

    def __init__(self, *, connected: bool = True, scenario: MockScenario = "ok") -> None:
        self.connected = connected
        self.scenario: MockScenario = scenario
        self.publish_calls = 0
        self._by_key: dict[str, tuple[str, PublishResult]] = {}
        self._published: dict[str, PublishResult] = {}

    def validate_listing(self, draft: ListingDraft, *, current_card_version: int | None = None) -> ReadinessReport:
        """Локальная проверка готовности."""
        return check_readiness(draft, current_card_version=current_card_version)

    def readiness(self, draft: ListingDraft, *, current_card_version: int | None = None) -> ReadinessReport:
        """Mock не имеет удалённых данных: совпадает с `validate_listing`."""
        return self.validate_listing(draft, current_card_version=current_card_version)

    def publish(
        self,
        draft: ListingDraft,
        *,
        idempotency_key: str,
        current_card_version: int | None = None,
        images: list[ImageBlob] | None = None,
    ) -> PublishResult:
        """Публикует in-memory; повтор с тем же ключом возвращает прежний результат."""
        del images
        fingerprint = compute_fingerprint(draft)
        base: dict[str, Any] = {
            "marketplace_id": draft.marketplace_id,
            "idempotency_key": idempotency_key,
            "fingerprint": fingerprint,
        }
        if not self.connected:
            return PublishResult(
                status=PublicationStatus.FAILED, error_code=MarketplaceErrorCode.CONNECTION_REQUIRED.value, **base
            )
        previous = self._by_key.get(idempotency_key)
        if previous is not None:
            if previous[0] != fingerprint:
                return PublishResult(
                    status=PublicationStatus.FAILED,
                    error_code=MarketplaceErrorCode.FINGERPRINT_CONFLICT.value,
                    message="Тот же idempotency_key использован с другим содержимым.",
                    **base,
                )
            return previous[1]
        report = self.readiness(draft, current_card_version=current_card_version)
        if report.blocking:
            return PublishResult(
                status=PublicationStatus.FAILED,
                error_code=MarketplaceErrorCode.READINESS_FAILED.value,
                issues=report.issues,
                **base,
            )
        self.publish_calls += 1
        if self.scenario == "timeout":
            return PublishResult(
                status=PublicationStatus.UNCONFIRMED,
                error_code=MarketplaceErrorCode.PUBLISH_UNCONFIRMED.value,
                retryable=True,
                inventory_item_skus=[draft.sku],
                **base,
            )
        if self.scenario == "api_error":
            return PublishResult(
                status=PublicationStatus.FAILED, error_code=MarketplaceErrorCode.API_ERROR.value, **base
            )
        mismatch = self.scenario == "readback_mismatch"
        listing_id = str(len(self._published) + 1)
        result = PublishResult(
            status=PublicationStatus.UNCONFIRMED if mismatch else PublicationStatus.PUBLISHED,
            error_code=MarketplaceErrorCode.READBACK_MISMATCH.value if mismatch else None,
            listing_id=listing_id,
            listing_url=f"http://localhost:8081/product/{draft.sku.lower()}/",
            inventory_item_skus=[draft.sku],
            image_urls=list(draft.image_urls),
            confirmed_via_readback=not mismatch,
            **base,
        )
        self._by_key[idempotency_key] = (fingerprint, result)
        self._published[draft.sku] = result
        return result

    def get_publication(self, ref: PublicationRef) -> PublicationSnapshot:
        """Read-back сохранённой in-memory публикации."""
        result = self._published.get(ref.sku or "")
        if result is None and ref.external_id:
            result = next((item for item in self._published.values() if item.listing_id == ref.external_id), None)
        if result is None:
            return PublicationSnapshot(
                found=False, status=PublicationStatus.NOT_SUBMITTED, checked_at=datetime.now(UTC)
            )
        return PublicationSnapshot(
            found=True,
            status=result.status,
            listing_id=result.listing_id,
            listing_url=result.listing_url,
            image_urls=list(result.image_urls),
            checked_at=datetime.now(UTC),
        )
