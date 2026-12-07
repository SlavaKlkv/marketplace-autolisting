"""Маршруты eBay Sandbox: статус подключения, readiness, публикация и read-back (Этап 7)."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any
from uuid import uuid4

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field

from app.config import Settings, get_settings
from app.marketplace.base import (
    ConnectionRequiredError,
    ListingDraft,
    MarketplaceErrorCode,
    PublicationRef,
    PublicationSnapshot,
    PublishResult,
    ReadinessReport,
)
from app.marketplace.ebay.adapter import EbayMarketplaceAdapter, build_ebay_adapter
from app.marketplace.ebay.auth import SANDBOX_API_BASE

router = APIRouter(prefix="/marketplace/ebay", tags=["marketplace"])


class ReadinessRequest(BaseModel):
    """Запрос проверки готовности черновика."""

    draft: ListingDraft
    current_card_version: int | None = None


class PublishRequest(BaseModel):
    """Запрос публикации в eBay Sandbox."""

    draft: ListingDraft
    idempotency_key: str = Field(min_length=1, max_length=255)
    current_card_version: int | None = None


class EbayStatusResponse(BaseModel):
    """Состояние подключения без секретов."""

    environment: str
    host: str
    marketplace_id: str
    application_credentials: bool
    user_authorization: bool
    connected: bool


def get_ebay_adapter(settings: Settings = Depends(get_settings)) -> Iterator[EbayMarketplaceAdapter]:
    """Создаёт eBay-адаптер на запрос; при `EBAY_ENV != sandbox` отвечает `PRODUCTION_HOST_BLOCKED`."""
    adapter = build_ebay_adapter(settings)
    try:
        yield adapter
    finally:
        adapter.close()


@router.get("/status", response_model=EbayStatusResponse, summary="Статус подключения eBay Sandbox")
def ebay_status(settings: Settings = Depends(get_settings)) -> EbayStatusResponse:
    """Показывает окружение и наличие ключей (секреты не возвращаются)."""
    has_app = bool(settings.ebay_sandbox_client_id and settings.ebay_sandbox_client_secret)
    has_user = has_app and bool(settings.ebay_sandbox_refresh_token)
    return EbayStatusResponse(
        environment=settings.ebay_env,
        host=SANDBOX_API_BASE,
        marketplace_id=settings.ebay_sandbox_marketplace_id,
        application_credentials=has_app,
        user_authorization=has_user,
        connected=has_user and settings.ebay_env == "sandbox",
    )


@router.get("/consent-url", summary="URL согласия пользователя (OAuth user authorization, Sandbox)")
def ebay_consent_url(adapter: EbayMarketplaceAdapter = Depends(get_ebay_adapter)) -> dict[str, str]:
    """Возвращает ссылку авторизации продавца; без client_id/RuName — `CONNECTION_REQUIRED`."""
    state = uuid4().hex
    return {"url": adapter.tokens.build_consent_url(state=state), "state": state}


@router.post("/readiness", response_model=ReadinessReport, summary="eBay Listing Readiness")
def ebay_readiness(
    body: ReadinessRequest, adapter: EbayMarketplaceAdapter = Depends(get_ebay_adapter)
) -> ReadinessReport:
    """Проверяет черновик; без подключения возвращает отчёт с блокирующим `CONNECTION_REQUIRED`."""
    return adapter.readiness(body.draft, current_card_version=body.current_card_version)


@router.post("/publish", response_model=PublishResult, summary="Публикация в eBay Sandbox")
def ebay_publish(body: PublishRequest, adapter: EbayMarketplaceAdapter = Depends(get_ebay_adapter)) -> PublishResult:
    """Публикует карточку; результат подтверждён только при `confirmed_via_readback=true`."""
    result = adapter.publish(
        body.draft, idempotency_key=body.idempotency_key, current_card_version=body.current_card_version
    )
    if result.error_code == MarketplaceErrorCode.CONNECTION_REQUIRED.value:
        raise ConnectionRequiredError()
    return result


@router.get("/publications", response_model=PublicationSnapshot, summary="Read-back публикации")
def ebay_get_publication(
    sku: str | None = Query(default=None),
    offer_id: str | None = Query(default=None),
    group_key: str | None = Query(default=None),
    adapter: EbayMarketplaceAdapter = Depends(get_ebay_adapter),
) -> PublicationSnapshot:
    """Читает фактическое состояние публикации (реконсиляция `UNCONFIRMED`)."""
    ref: dict[str, Any] = {
        "sku": sku,
        "offer_id": offer_id,
        "inventory_item_group_key": group_key,
        "marketplace_id": adapter.marketplace_id,
    }
    return adapter.get_publication(PublicationRef(**ref))
