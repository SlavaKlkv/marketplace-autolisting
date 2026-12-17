"""Маршруты pre-flight аудита и пакетного Preview -> Diff -> Apply для карточек."""

from __future__ import annotations

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.v1.stage5_deps import get_request_locale
from app.config import Settings, get_settings
from app.deps import get_sync_session
from app.services import card_versioning as versioning
from app.services.advisory_locks import resolve_lock_database_url
from app.services.bulk_preview import BulkPreviewResult, CardSnapshot, apply_bulk_changes, build_bulk_preview
from app.services.health_audit import PreflightHealthSummary, audit_card_preflight, send_preflight_alerts
from app.services.localization import system_messages
from app.utils.concurrency import gather_bounded

router = APIRouter(prefix="/cards", tags=["cards · bulk"])


class BulkPreviewRequest(BaseModel):
    """Запрос предпросмотра пакетных правок карточек."""

    patches: dict[str, dict[str, Any]] = Field(default_factory=dict)
    require_images: bool = True


class BulkApplyRequest(BaseModel):
    """Запрос применения пакетных правок с проверкой expected_versions."""

    patches: dict[str, dict[str, Any]] = Field(default_factory=dict)
    expected_versions: dict[str, str] = Field(default_factory=dict)
    actor: str = "operator"


class BulkApplyResponse(BaseModel):
    """Итог пакетного применения правок."""

    applied_card_ids: list[str]


def _extract_card_fields(payload: Any) -> dict[str, Any]:
    if not isinstance(payload, dict):
        return {}
    fields = payload.get("fields")
    result = dict(fields) if isinstance(fields, dict) else {}
    price_obj = payload.get("price")
    if isinstance(price_obj, dict):
        if "price" not in result and price_obj.get("amount") is not None:
            result["price"] = str(price_obj["amount"])
        if "currency" not in result and price_obj.get("currency"):
            result["currency"] = str(price_obj["currency"])
    return result


@router.post("/bulk/preview", response_model=BulkPreviewResult)
def bulk_preview_cards(
    body: BulkPreviewRequest,
    session: Session = Depends(get_sync_session),
    request_locale: Annotated[str | None, Depends(get_request_locale)] = None,
) -> BulkPreviewResult:
    """Строит diff, pre-flight аудит и expected_versions для пакета карточек."""
    snapshots: dict[str, CardSnapshot] = {}
    for raw_id in body.patches:
        card = versioning.get_latest_card(session, UUID(raw_id))
        snapshots[raw_id] = CardSnapshot(
            card_id=raw_id,
            version_number=card.version,
            payload=_extract_card_fields(card.payload),
        )
    result = build_bulk_preview(snapshots, body.patches, require_images=body.require_images)
    items = [
        item.model_copy(
            update={"preflight": system_messages.localize_preflight_summary(item.preflight, request_locale)}
        )
        for item in result.items
    ]
    return result.model_copy(update={"items": items})


@router.post("/bulk/apply", response_model=BulkApplyResponse)
def bulk_apply_cards(
    body: BulkApplyRequest,
    session: Session = Depends(get_sync_session),
    settings: Settings = Depends(get_settings),
) -> BulkApplyResponse:
    """Применяет пакетные правки под advisory locks с OCC-проверкой и откатом при ошибке."""
    snapshots: dict[str, CardSnapshot] = {}
    for raw_id in body.patches:
        card = versioning.get_latest_card(session, UUID(raw_id))
        snapshots[raw_id] = CardSnapshot(
            card_id=raw_id,
            version_number=card.version,
            payload=_extract_card_fields(card.payload),
        )

    def _apply(card_id: str, merged_fields: dict[str, Any]) -> None:
        patch = dict(body.patches[card_id])
        price_val = patch.pop("price", None)
        currency_val = patch.pop("currency", None)
        price_payload: dict[str, Any] | None = None
        if price_val is not None or currency_val is not None:
            amount = str(price_val if price_val is not None else merged_fields.get("price") or "").strip()
            currency = str(currency_val if currency_val is not None else merged_fields.get("currency") or "").strip()
            if amount and currency:
                price_payload = {"amount": amount, "currency": currency.upper()}
        versioning.edit_card(
            session,
            UUID(card_id),
            field_edits=patch or None,
            price=price_payload,
            actor=body.actor,
        )

    def _restore(card_id: str, _original_fields: dict[str, Any]) -> None:
        session.rollback()

    applied = apply_bulk_changes(
        snapshots,
        body.patches,
        body.expected_versions,
        database_url=resolve_lock_database_url(session, settings.sync_database_url),
        apply_fn=_apply,
        restore_fn=_restore,
    )
    session.commit()
    return BulkApplyResponse(applied_card_ids=applied)


@router.get("/{card_id}/preflight", response_model=PreflightHealthSummary)
def card_preflight_audit(
    card_id: UUID,
    require_images: bool = True,
    session: Session = Depends(get_sync_session),
    request_locale: Annotated[str | None, Depends(get_request_locale)] = None,
) -> PreflightHealthSummary:
    """Возвращает результат pre-flight аудита актуальной версии карточки."""
    card = versioning.get_latest_card(session, card_id)
    fields = _extract_card_fields(card.payload)
    summary = audit_card_preflight(fields, require_images=require_images)
    return system_messages.localize_preflight_summary(summary, request_locale)


class PreflightNotifyRequest(BaseModel):
    """Параметры отправки pre-flight алертов в Webhook / Telegram."""

    require_images: bool = True
    webhook_url: str = ""
    telegram_bot_token: str = ""
    telegram_chat_id: str = ""


class PreflightNotifyResponse(BaseModel):
    """Результат pre-flight аудита и доставки алертов."""

    card_id: str
    summary: PreflightHealthSummary
    delivered: list[str]
    errors: list[str]


class BulkPreflightNotifyRequest(PreflightNotifyRequest):
    """Пакетный pre-flight аудит и рассылка алертов по списку карточек."""

    card_ids: list[UUID] = Field(default_factory=list)
    concurrency_limit: int = Field(default=8, ge=1, le=32)


@router.post("/{card_id}/preflight/notify", response_model=PreflightNotifyResponse)
async def notify_card_preflight(
    card_id: UUID,
    body: PreflightNotifyRequest,
    session: Session = Depends(get_sync_session),
    request_locale: Annotated[str | None, Depends(get_request_locale)] = None,
) -> PreflightNotifyResponse:
    """Запускает pre-flight аудит карточки и отправляет алерты в Webhook/Telegram."""
    card = versioning.get_latest_card(session, card_id)
    summary = audit_card_preflight(_extract_card_fields(card.payload), require_images=body.require_images)
    delivered, errors = await send_preflight_alerts(
        summary,
        card_id=str(card_id),
        webhook_url=body.webhook_url,
        telegram_bot_token=body.telegram_bot_token,
        telegram_chat_id=body.telegram_chat_id,
    )
    return PreflightNotifyResponse(
        card_id=str(card_id),
        summary=system_messages.localize_preflight_summary(summary, request_locale),
        delivered=delivered,
        errors=errors,
    )


@router.post("/bulk/preflight/notify", response_model=list[PreflightNotifyResponse])
async def bulk_notify_card_preflight(
    body: BulkPreflightNotifyRequest,
    session: Session = Depends(get_sync_session),
    request_locale: Annotated[str | None, Depends(get_request_locale)] = None,
) -> list[PreflightNotifyResponse]:
    """Пакетно проверяет карточки и рассылает алерты через ограниченный параллелизм gather_bounded."""
    audited: list[tuple[str, PreflightHealthSummary]] = []
    for cid in body.card_ids:
        card = versioning.get_latest_card(session, cid)
        summary = audit_card_preflight(_extract_card_fields(card.payload), require_images=body.require_images)
        audited.append((str(cid), summary))

    async def _send_one(cid_str: str, summary: PreflightHealthSummary) -> PreflightNotifyResponse:
        delivered, errors = await send_preflight_alerts(
            summary,
            card_id=cid_str,
            webhook_url=body.webhook_url,
            telegram_bot_token=body.telegram_bot_token,
            telegram_chat_id=body.telegram_chat_id,
        )
        return PreflightNotifyResponse(
            card_id=cid_str,
            summary=system_messages.localize_preflight_summary(summary, request_locale),
            delivered=delivered,
            errors=errors,
        )

    return await gather_bounded(
        [_send_one(cid_str, summary) for cid_str, summary in audited],
        limit=body.concurrency_limit,
    )
