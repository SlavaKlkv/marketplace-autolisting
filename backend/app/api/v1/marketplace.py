"""Маршруты eBay Sandbox: статус подключения, readiness, публикация и read-back (Этап 7)."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.deps import get_sync_session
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
from app.services.ebay_publishing import (
    BulkCardPublishResult,
    CardPublicationResult,
    check_card_readiness,
    get_job_publications,
    publish_card_to_ebay,
    publish_cards_bulk,
    refresh_card_publication,
)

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


class ExchangeCodeRequest(BaseModel):
    """Запрос обмена OAuth authorization code на refresh token."""

    code: str = Field(min_length=1)


class ExchangeCodeResponse(BaseModel):
    """Результат обмена authorization code для сохранения в `EBAY_SANDBOX_REFRESH_TOKEN`."""

    refresh_token: str | None = None
    expires_in: int | None = None


class BulkPublishCardsRequest(BaseModel):
    """Запрос массовой публикации карточек в eBay Sandbox."""

    card_ids: list[UUID] = Field(min_length=1, max_length=100)


class PublishCardRequest(BaseModel):
    """Параметры одиночной публикации карточки."""

    idempotency_key: str | None = Field(default=None, max_length=255)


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


@router.post("/exchange-code", response_model=ExchangeCodeResponse, summary="Обмен OAuth code на refresh token")
def ebay_exchange_code(
    body: ExchangeCodeRequest,
    adapter: EbayMarketplaceAdapter = Depends(get_ebay_adapter),
) -> ExchangeCodeResponse:
    """Обменивает authorization code из Sandbox OAuth на `refresh_token` для `.env`."""
    payload = adapter.tokens.exchange_authorization_code(body.code)
    return ExchangeCodeResponse(
        refresh_token=payload.get("refresh_token"),
        expires_in=payload.get("expires_in"),
    )


@router.get(
    "/jobs/{job_id}/publications",
    response_model=list[CardPublicationResult],
    summary="Статусы публикаций карточек задачи на eBay Sandbox",
)
def ebay_job_publications(
    job_id: UUID,
    session: Session = Depends(get_sync_session),
) -> list[CardPublicationResult]:
    """Возвращает последние статусы публикаций по всем карточкам задачи."""
    return get_job_publications(session, job_id)


@router.post(
    "/cards/publish-bulk",
    response_model=BulkCardPublishResult,
    summary="Массовая публикация карточек на eBay Sandbox",
)
def ebay_publish_cards_bulk(
    body: BulkPublishCardsRequest,
    session: Session = Depends(get_sync_session),
    adapter: EbayMarketplaceAdapter = Depends(get_ebay_adapter),
    settings: Settings = Depends(get_settings),
) -> BulkCardPublishResult:
    """Публикует выбранные одобренные карточки в eBay Sandbox и возвращает сводку итогов."""
    return publish_cards_bulk(session, body.card_ids, adapter, settings)


@router.post(
    "/cards/{card_id}/readiness",
    response_model=ReadinessReport,
    summary="Проверка готовности карточки к публикации на eBay Sandbox",
)
def ebay_card_readiness(
    card_id: UUID,
    session: Session = Depends(get_sync_session),
    adapter: EbayMarketplaceAdapter = Depends(get_ebay_adapter),
    settings: Settings = Depends(get_settings),
) -> ReadinessReport:
    """Проверяет готовность конкретной карточки (структура, цена, медиа, политики и аспекты eBay)."""
    return check_card_readiness(session, card_id, adapter, settings)


@router.post(
    "/cards/{card_id}/publish",
    response_model=CardPublicationResult,
    summary="Публикация карточки в eBay Sandbox",
)
def ebay_publish_card(
    card_id: UUID,
    body: PublishCardRequest | None = None,
    session: Session = Depends(get_sync_session),
    adapter: EbayMarketplaceAdapter = Depends(get_ebay_adapter),
    settings: Settings = Depends(get_settings),
) -> CardPublicationResult:
    """Публикует одну одобренную карточку в eBay Sandbox с read-back подтверждением."""
    key = body.idempotency_key if body is not None else None
    return publish_card_to_ebay(session, card_id, adapter, settings, idempotency_key=key)


@router.post(
    "/cards/{card_id}/refresh",
    response_model=CardPublicationResult,
    summary="Read-back проверка публикации карточки на eBay Sandbox",
)
def ebay_refresh_card_publication(
    card_id: UUID,
    session: Session = Depends(get_sync_session),
    adapter: EbayMarketplaceAdapter = Depends(get_ebay_adapter),
) -> CardPublicationResult:
    """Сверяет фактический статус публикации на eBay Sandbox и обновляет запись в БД."""
    return refresh_card_publication(session, card_id, adapter)
