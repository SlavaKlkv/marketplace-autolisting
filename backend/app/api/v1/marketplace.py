"""Маршруты публикации карточек в локальный магазин WooCommerce."""

from __future__ import annotations

from collections.abc import Iterator
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.deps import get_sync_session
from app.marketplace.base import ReadinessReport
from app.marketplace.woocommerce.adapter import WooCommerceAdapter, build_woocommerce_adapter
from app.services.marketplace_publishing import (
    BulkCardPublishResult,
    CardPublicationResult,
    check_card_readiness,
    get_job_publications,
    publish_card,
    publish_cards_bulk,
    refresh_card_publication,
)

router = APIRouter(prefix="/marketplace/woocommerce", tags=["marketplace"])


class BulkPublishCardsRequest(BaseModel):
    """Запрос массовой публикации карточек в WooCommerce."""

    card_ids: list[UUID] = Field(min_length=1, max_length=100)


class PublishCardRequest(BaseModel):
    """Параметры одиночной публикации карточки."""

    idempotency_key: str | None = Field(default=None, max_length=255)


class WooCommerceStatusResponse(BaseModel):
    """Состояние подключения к магазину WooCommerce без секретов."""

    provider: str = "woocommerce"
    store_url: str
    admin_url: str
    currency: str
    credentials: bool
    connected: bool


def get_woocommerce_adapter(settings: Settings = Depends(get_settings)) -> Iterator[WooCommerceAdapter]:
    """Создаёт адаптер WooCommerce на запрос."""
    adapter = build_woocommerce_adapter(settings)
    try:
        yield adapter
    finally:
        adapter.close()


@router.get("/status", response_model=WooCommerceStatusResponse, summary="Статус подключения к WooCommerce")
def woocommerce_status(adapter: WooCommerceAdapter = Depends(get_woocommerce_adapter)) -> WooCommerceStatusResponse:
    """Показывает адрес витрины/админки, наличие кредов и доступность REST API."""
    return WooCommerceStatusResponse(**adapter.connection_status())


@router.get(
    "/jobs/{job_id}/publications",
    response_model=list[CardPublicationResult],
    summary="Статусы публикаций карточек задачи в WooCommerce",
)
def woocommerce_job_publications(
    job_id: UUID,
    session: Session = Depends(get_sync_session),
) -> list[CardPublicationResult]:
    """Возвращает последние статусы публикаций по всем карточкам задачи."""
    return get_job_publications(session, job_id)


@router.post(
    "/cards/publish-bulk",
    response_model=BulkCardPublishResult,
    summary="Массовая публикация карточек в WooCommerce",
)
def woocommerce_publish_cards_bulk(
    body: BulkPublishCardsRequest,
    session: Session = Depends(get_sync_session),
    adapter: WooCommerceAdapter = Depends(get_woocommerce_adapter),
    settings: Settings = Depends(get_settings),
) -> BulkCardPublishResult:
    """Публикует выбранные одобренные карточки в WooCommerce и возвращает сводку итогов."""
    return publish_cards_bulk(session, body.card_ids, adapter, settings)


@router.post(
    "/cards/{card_id}/readiness",
    response_model=ReadinessReport,
    summary="Проверка готовности карточки к публикации в WooCommerce",
)
def woocommerce_card_readiness(
    card_id: UUID,
    session: Session = Depends(get_sync_session),
    adapter: WooCommerceAdapter = Depends(get_woocommerce_adapter),
    settings: Settings = Depends(get_settings),
) -> ReadinessReport:
    """Проверяет готовность конкретной карточки (версия, SKU, заголовок, цена в валюте магазина)."""
    return check_card_readiness(session, card_id, adapter, settings)


@router.post(
    "/cards/{card_id}/publish",
    response_model=CardPublicationResult,
    summary="Публикация карточки в WooCommerce",
)
def woocommerce_publish_card(
    card_id: UUID,
    body: PublishCardRequest | None = None,
    session: Session = Depends(get_sync_session),
    adapter: WooCommerceAdapter = Depends(get_woocommerce_adapter),
    settings: Settings = Depends(get_settings),
) -> CardPublicationResult:
    """Публикует одну одобренную карточку в WooCommerce с read-back подтверждением."""
    key = body.idempotency_key if body is not None else None
    return publish_card(session, card_id, adapter, settings, idempotency_key=key)


@router.post(
    "/cards/{card_id}/refresh",
    response_model=CardPublicationResult,
    summary="Read-back проверка публикации карточки в WooCommerce",
)
def woocommerce_refresh_card_publication(
    card_id: UUID,
    session: Session = Depends(get_sync_session),
    adapter: WooCommerceAdapter = Depends(get_woocommerce_adapter),
) -> CardPublicationResult:
    """Сверяет фактический статус товара в WooCommerce и обновляет запись в БД."""
    return refresh_card_publication(session, card_id, adapter)
