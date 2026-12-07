from __future__ import annotations

from typing import Any

from app.marketplace.base import MarketplaceErrorCode, PublishResult, ReadinessReport, SkuOutcome
from app.marketplace.ebay.publish.state import PublishState
from app.schemas.enums import PublicationStatus


def blocked_result(report: ReadinessReport, base: dict[str, Any]) -> PublishResult:
    codes = {issue.code for issue in report.blocking}
    if MarketplaceErrorCode.FINGERPRINT_CONFLICT.value in codes:
        code = MarketplaceErrorCode.FINGERPRINT_CONFLICT.value
    elif MarketplaceErrorCode.VERSION_CONFLICT.value in codes:
        code = MarketplaceErrorCode.VERSION_CONFLICT.value
    elif MarketplaceErrorCode.CONNECTION_REQUIRED.value in codes:
        code = MarketplaceErrorCode.CONNECTION_REQUIRED.value
    else:
        code = MarketplaceErrorCode.READINESS_FAILED.value
    return PublishResult(
        status=PublicationStatus.FAILED,
        error_code=code,
        message="Публикация заблокирована: " + ", ".join(sorted(codes)),
        issues=report.issues,
        **base,
    )


def failure(
    state: PublishState, base: dict[str, Any], code: str, message: str, *, retryable: bool = False
) -> PublishResult:
    return PublishResult(
        status=PublicationStatus.FAILED,
        error_code=code,
        message=message,
        retryable=retryable,
        inventory_item_skus=state.skus,
        inventory_item_group_key=state.group_key,
        offer_ids=state.offer_ids,
        sku_results=state.outcomes,
        warnings=state.warnings,
        **base,
    )


def unconfirmed(state: PublishState, base: dict[str, Any], code: str, message: str) -> PublishResult:
    return PublishResult(
        status=PublicationStatus.UNCONFIRMED,
        error_code=code,
        message=message,
        retryable=True,
        listing_id=state.listing_id,
        inventory_item_skus=state.skus,
        inventory_item_group_key=state.group_key,
        offer_ids=state.offer_ids,
        image_urls=state.image_urls,
        sku_results=state.outcomes,
        warnings=state.warnings,
        listing_fees=state.fees,
        **base,
    )


def partial(state: PublishState, base: dict[str, Any], failed: list[SkuOutcome], total: int) -> PublishResult:
    some_ok = len(failed) < total
    return PublishResult(
        status=PublicationStatus.FAILED,
        error_code=MarketplaceErrorCode.PARTIAL_SUCCESS.value if some_ok else MarketplaceErrorCode.API_ERROR.value,
        message=f"Ошибки по {len(failed)} из {total} SKU на шаге {state.stage}; группа не опубликована.",
        retryable=True,
        partial=some_ok,
        inventory_item_skus=state.skus,
        inventory_item_group_key=state.group_key,
        offer_ids=state.offer_ids,
        sku_results=state.outcomes,
        warnings=state.warnings,
        **base,
    )


def finish_success(state: PublishState, base: dict[str, Any]) -> PublishResult:
    return PublishResult(
        status=PublicationStatus.PUBLISHED,
        listing_id=state.listing_id,
        inventory_item_skus=state.skus,
        inventory_item_group_key=state.group_key,
        offer_ids=state.offer_ids,
        image_urls=state.image_urls,
        sku_results=state.outcomes,
        warnings=state.warnings,
        listing_fees=state.fees,
        confirmed_via_readback=True,
        **base,
    )


def finish_with_mismatches(state: PublishState, base: dict[str, Any], mismatches: list[str]) -> PublishResult:
    return unconfirmed(
        state,
        base,
        MarketplaceErrorCode.READBACK_MISMATCH.value,
        "Read-back не подтвердил публикацию: " + "; ".join(mismatches),
    )
