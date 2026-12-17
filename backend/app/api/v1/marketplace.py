"""Маршруты публикации карточек в локальный магазин WooCommerce."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.v1.stage5_deps import get_request_locale
from app.config import Settings, get_settings
from app.deps import get_sync_session
from app.marketplace.base import ReadinessReport
from app.marketplace.woocommerce.adapter import WooCommerceAdapter, build_woocommerce_adapter
from app.services.localization import system_messages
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
    request_locale: Annotated[str | None, Depends(get_request_locale)] = None,
) -> list[CardPublicationResult]:
    """Возвращает последние статусы публикаций по всем карточкам задачи."""
    return [_localize_publication_result(result, request_locale) for result in get_job_publications(session, job_id)]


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
    request_locale: Annotated[str | None, Depends(get_request_locale)] = None,
) -> BulkCardPublishResult:
    """Публикует выбранные одобренные карточки в WooCommerce и возвращает сводку итогов."""
    return _localize_bulk_result(publish_cards_bulk(session, body.card_ids, adapter, settings), request_locale)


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
    request_locale: Annotated[str | None, Depends(get_request_locale)] = None,
) -> ReadinessReport:
    """Проверяет готовность конкретной карточки (версия, SKU, заголовок, цена в валюте магазина)."""
    report = check_card_readiness(session, card_id, adapter, settings)
    return system_messages.localize_marketplace_report(report, request_locale)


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
    request_locale: Annotated[str | None, Depends(get_request_locale)] = None,
) -> CardPublicationResult:
    """Публикует одну одобренную карточку в WooCommerce с read-back подтверждением."""
    key = body.idempotency_key if body is not None else None
    return _localize_publication_result(
        publish_card(session, card_id, adapter, settings, idempotency_key=key), request_locale
    )


@router.post(
    "/cards/{card_id}/refresh",
    response_model=CardPublicationResult,
    summary="Read-back проверка публикации карточки в WooCommerce",
)
def woocommerce_refresh_card_publication(
    card_id: UUID,
    session: Session = Depends(get_sync_session),
    adapter: WooCommerceAdapter = Depends(get_woocommerce_adapter),
    request_locale: Annotated[str | None, Depends(get_request_locale)] = None,
) -> CardPublicationResult:
    """Сверяет фактический статус товара в WooCommerce и обновляет запись в БД."""
    return _localize_publication_result(refresh_card_publication(session, card_id, adapter), request_locale)


def _localize_publication_result(result: CardPublicationResult, locale: str | None) -> CardPublicationResult:
    """Локализует сообщение об ошибке и замечания готовности в результате публикации."""
    update: dict[str, object] = {}
    if result.error_message:
        update["error_message"] = system_messages.localize_publication_error(
            result.error_code, result.error_message, locale
        )
    if result.issues:
        update["issues"] = system_messages.localize_marketplace_issue_list(list(result.issues), locale)
    return result.model_copy(update=update) if update else result


def _localize_bulk_result(result: BulkCardPublishResult, locale: str | None) -> BulkCardPublishResult:
    """Локализует замечания во всех результатах массовой публикации."""
    if not result.results:
        return result
    return result.model_copy(
        update={"results": [_localize_publication_result(item, locale) for item in result.results]}
    )
