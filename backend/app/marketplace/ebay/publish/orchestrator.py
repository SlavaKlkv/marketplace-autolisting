"""Оркестрация публикации eBay: readiness, media, single/variation, обработка ошибок."""

from __future__ import annotations

import math
from typing import TYPE_CHECKING, Any

from app.marketplace.base import (
    ConnectionRequiredError,
    ListingDraft,
    MarketplaceApiError,
    MarketplaceErrorCode,
    MarketplaceTimeoutError,
    PublishResult,
    RateLimitExceededError,
    compute_fingerprint,
)
from app.marketplace.ebay.publish.media import prepare_media
from app.marketplace.ebay.publish.results import blocked_result, failure, unconfirmed
from app.marketplace.ebay.publish.single import publish_single
from app.marketplace.ebay.publish.state import PublishState
from app.marketplace.ebay.publish.variation import publish_variation
from app.schemas.enums import PublicationStatus

if TYPE_CHECKING:
    from app.marketplace.ebay.adapter import EbayMarketplaceAdapter

BUCKET_INVENTORY = "inventory"


class PublishOrchestrator:
    """Сценарий publish для EbayMarketplaceAdapter."""

    def __init__(self, adapter: EbayMarketplaceAdapter) -> None:
        self._adapter = adapter

    def publish(
        self, draft: ListingDraft, *, idempotency_key: str, current_card_version: int | None = None
    ) -> PublishResult:
        adapter = self._adapter
        base: dict[str, Any] = {
            "marketplace_id": draft.marketplace_id,
            "idempotency_key": idempotency_key,
            "fingerprint": compute_fingerprint(draft),
        }
        if not adapter.is_connected:
            return PublishResult(
                status=PublicationStatus.FAILED,
                error_code=MarketplaceErrorCode.CONNECTION_REQUIRED.value,
                message="Подключение к eBay Sandbox не настроено; экспорт вместо публикации не выполняется.",
                **base,
            )
        state = PublishState()
        try:
            report = adapter.readiness(draft, current_card_version=current_card_version)
            if report.blocking:
                return blocked_result(report, base)
            payload_draft, media_issues = prepare_media(
                draft,
                state,
                client=adapter._client,
                settings=adapter.settings,
                media=adapter.media,
                upload_media=adapter._upload_media,
            )
            if media_issues:
                return PublishResult(
                    status=PublicationStatus.FAILED,
                    error_code=MarketplaceErrorCode.MEDIA_REJECTED.value,
                    message="Медиа не прошли проверку: " + "; ".join(i.code for i in media_issues),
                    issues=media_issues,
                    **base,
                )
            reservation_size = self._clamp(self._reservation_size(payload_draft))
            with adapter.limiter.reserve(BUCKET_INVENTORY, reservation_size) as reservation:
                if payload_draft.is_variation:
                    return publish_variation(adapter.inventory, payload_draft, state, reservation, base)
                return publish_single(adapter.inventory, payload_draft, state, reservation, base)
        except ConnectionRequiredError:
            return PublishResult(
                status=PublicationStatus.FAILED,
                error_code=MarketplaceErrorCode.CONNECTION_REQUIRED.value,
                message="Подключение к eBay Sandbox не настроено.",
                **base,
            )
        except RateLimitExceededError as exc:
            return failure(state, base, MarketplaceErrorCode.RATE_LIMITED.value, exc.message, retryable=True)
        except MarketplaceTimeoutError as exc:
            if state.stage == "publish" and exc.request_sent:
                return unconfirmed(
                    state,
                    base,
                    MarketplaceErrorCode.PUBLISH_UNCONFIRMED.value,
                    "Таймаут при публикации: результат неизвестен. Проверьте через get_publication.",
                )
            return failure(state, base, MarketplaceErrorCode.TIMEOUT.value, exc.message, retryable=True)
        except MarketplaceApiError as exc:
            if state.stage == "publish" and exc.status_code >= 500:
                return unconfirmed(
                    state,
                    base,
                    MarketplaceErrorCode.PUBLISH_UNCONFIRMED.value,
                    f"eBay вернул {exc.status_code} при публикации.",
                )
            code = (
                MarketplaceErrorCode.RATE_LIMITED.value
                if exc.status_code == 429
                else MarketplaceErrorCode.API_ERROR.value
            )
            return failure(state, base, code, exc.message, retryable=exc.retryable)

    @staticmethod
    def _reservation_size(draft: ListingDraft) -> int:
        count = max(1, len(draft.variants))
        estimate = 7 if not draft.is_variation else 5 + 4 * count + 2 * math.ceil(count / 25)
        return estimate

    def _clamp(self, estimate: int) -> int:
        adapter = self._adapter
        return min(estimate, min(rule.limit for rule in adapter.limiter.rules_for(BUCKET_INVENTORY)))
