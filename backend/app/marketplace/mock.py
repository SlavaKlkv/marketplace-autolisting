"""`MockMarketplaceAdapter` — детерминированный адаптер ТОЛЬКО для unit-тестов.

Не используется как runtime-fallback: при отсутствии подключения к реальной площадке API возвращает
`CONNECTION_REQUIRED`, а не публикует через mock. Адаптер повторяет ключевые гарантии контракта:
локальный readiness, идемпотентность по `idempotency_key`, конфликт fingerprint и сценарные сбои.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, Literal

from app.marketplace.base import (
    ListingDraft,
    MarketplaceErrorCode,
    PublicationRef,
    PublicationSnapshot,
    PublishResult,
    ReadinessReport,
    compute_fingerprint,
)
from app.marketplace.ebay.readiness import ReadinessContext, check_readiness
from app.schemas.enums import PublicationStatus

MockScenario = Literal["ok", "timeout", "partial", "readback_mismatch", "api_error"]


class MockMarketplaceAdapter:
    """In-memory адаптер: хранит публикации по SKU/ключу группы и умеет имитировать сбои."""

    marketplace_code = "mock"

    def __init__(self, *, connected: bool = True, scenario: MockScenario = "ok") -> None:
        self.connected = connected
        self.scenario: MockScenario = scenario
        self.publish_calls = 0
        self._by_key: dict[str, tuple[str, PublishResult]] = {}
        self._published: dict[str, PublishResult] = {}

    def validate_listing(self, draft: ListingDraft, *, current_card_version: int | None = None) -> ReadinessReport:
        """Локальная проверка теми же правилами, что и у eBay-адаптера."""
        return check_readiness(
            draft, ReadinessContext(now=datetime.now(UTC)), current_card_version=current_card_version
        )

    def readiness(self, draft: ListingDraft, *, current_card_version: int | None = None) -> ReadinessReport:
        """Mock не имеет удалённых данных: совпадает с `validate_listing`."""
        return self.validate_listing(draft, current_card_version=current_card_version)

    def publish(
        self, draft: ListingDraft, *, idempotency_key: str, current_card_version: int | None = None
    ) -> PublishResult:
        """Публикует in-memory; повтор с тем же ключом возвращает прежний результат."""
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
        skus = [v.sku for v in draft.variants] or [draft.sku]
        if self.scenario == "timeout":
            return PublishResult(
                status=PublicationStatus.UNCONFIRMED,
                error_code=MarketplaceErrorCode.PUBLISH_UNCONFIRMED.value,
                retryable=True,
                inventory_item_skus=skus,
                **base,
            )
        if self.scenario == "partial" and len(skus) > 1:
            return PublishResult(
                status=PublicationStatus.FAILED,
                error_code=MarketplaceErrorCode.PARTIAL_SUCCESS.value,
                partial=True,
                retryable=True,
                inventory_item_skus=skus,
                **base,
            )
        if self.scenario == "api_error":
            return PublishResult(
                status=PublicationStatus.FAILED, error_code=MarketplaceErrorCode.API_ERROR.value, **base
            )
        mismatch = self.scenario == "readback_mismatch"
        result = PublishResult(
            status=PublicationStatus.UNCONFIRMED if mismatch else PublicationStatus.PUBLISHED,
            error_code=MarketplaceErrorCode.READBACK_MISMATCH.value if mismatch else None,
            listing_id=f"mock-{len(self._published) + 1}",
            inventory_item_skus=skus,
            inventory_item_group_key=draft.sku if draft.is_variation else None,
            offer_ids={sku: f"offer-{sku}" for sku in skus},
            image_urls=list(draft.image_urls),
            confirmed_via_readback=not mismatch,
            **base,
        )
        self._by_key[idempotency_key] = (fingerprint, result)
        self._published[draft.sku] = result
        return result

    def get_publication(self, ref: PublicationRef) -> PublicationSnapshot:
        """Состояние по SKU/ключу группы из памяти."""
        result = self._published.get(ref.inventory_item_group_key or ref.sku or "")
        if result is None:
            return PublicationSnapshot(found=False, status=PublicationStatus.NOT_SUBMITTED)
        return PublicationSnapshot(
            found=True,
            status=result.status,
            listing_id=result.listing_id,
            offers=[{"offer_id": oid, "sku": sku} for sku, oid in result.offer_ids.items()],
            image_urls=result.image_urls,
            checked_at=datetime.now(UTC),
        )
