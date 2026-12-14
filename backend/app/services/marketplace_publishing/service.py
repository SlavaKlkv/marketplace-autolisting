"""Операции проверки готовности, публикации, read-back сверки и истории публикаций WooCommerce."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.errors import AppError
from app.marketplace.base import (
    ListingDraft,
    MarketplaceErrorCode,
    PublicationRef,
    PublishResult,
    ReadinessIssue,
    ReadinessReport,
)
from app.marketplace.woocommerce.adapter import WooCommerceAdapter
from app.models import MarketplacePublication, ProductCard
from app.schemas.enums import ApprovalStatus, PublicationStatus
from app.services import card_versioning as versioning
from app.services.advisory_locks import advisory_locks, resolve_lock_database_url
from app.services.marketplace_publishing.draft_builder import build_listing_draft_from_card
from app.services.marketplace_publishing.images import load_card_images
from app.services.marketplace_publishing.schemas import BulkCardPublishResult, CardPublicationResult


def _card_title(card: ProductCard) -> str | None:
    fields = card.payload.get("fields") if isinstance(card.payload, dict) else None
    if isinstance(fields, dict):
        title = fields.get("title")
        if title:
            return str(title)
    return None


def _publication_row_to_result(
    row: MarketplacePublication,
    *,
    card_id: UUID,
    title: str | None = None,
    issues: list[ReadinessIssue] | None = None,
    warnings: list[str] | None = None,
) -> CardPublicationResult:
    """Преобразует ORM-запись `MarketplacePublication` в ответ API/UI."""
    response = row.response_payload if isinstance(row.response_payload, dict) else {}
    error = row.error_details if isinstance(row.error_details, dict) else {}
    status = PublicationStatus(row.publication_status)
    return CardPublicationResult(
        card_id=card_id,
        title=title,
        status=status,
        confirmed_via_readback=bool(response.get("confirmed_via_readback", status == PublicationStatus.PUBLISHED)),
        listing_id=row.external_listing_id,
        listing_url=response.get("listing_url"),
        admin_url=response.get("admin_url"),
        sku=row.external_item_id,
        marketplace_id=row.marketplace_id,
        error_code=error.get("code"),
        error_message=error.get("message"),
        issues=issues or [],
        warnings=warnings or list(response.get("warnings") or []),
        updated_at=row.updated_at,
    )


def _upsert_publication_record(
    session: Session,
    *,
    card: ProductCard,
    draft: ListingDraft,
    result: PublishResult,
    idempotency_key: str,
) -> MarketplacePublication:
    """Создаёт или обновляет запись публикации в БД по `idempotency_key`."""
    row = session.execute(
        select(MarketplacePublication).where(MarketplacePublication.idempotency_key == idempotency_key)
    ).scalar_one_or_none()
    fields = result.to_publication_fields(draft)
    response_payload = result.model_dump(mode="json")
    request_payload = draft.model_dump(mode="json")
    if row is None:
        row = MarketplacePublication(
            processing_job_id=card.processing_job_id,
            product_card_id=card.id,
            product_card_version=card.version,
            adapter_key=fields["adapter_key"],
            marketplace_id=fields["marketplace_id"],
            external_category_id=fields["external_category_id"],
            external_item_id=fields["external_item_id"],
            external_offer_id=fields["external_offer_id"],
            external_listing_id=fields["external_listing_id"],
            idempotency_key=idempotency_key,
            approved_fingerprint=fields["approved_fingerprint"] or card.fingerprint,
            publication_status=fields["publication_status"],
            media_manifest=fields["media_manifest"],
            request_payload=request_payload,
            response_payload=response_payload,
            error_details=fields["error_details"],
        )
        session.add(row)
    else:
        row.product_card_id = card.id
        row.product_card_version = card.version
        row.external_category_id = fields["external_category_id"]
        row.external_item_id = fields["external_item_id"]
        row.external_offer_id = fields["external_offer_id"]
        row.external_listing_id = fields["external_listing_id"]
        row.approved_fingerprint = fields["approved_fingerprint"] or card.fingerprint
        row.publication_status = fields["publication_status"]
        row.media_manifest = fields["media_manifest"]
        row.request_payload = request_payload
        row.response_payload = response_payload
        row.error_details = fields["error_details"]

    card.publication_status = result.status.value
    session.commit()
    session.refresh(row)
    return row


def check_card_readiness(
    session: Session,
    card_id: UUID,
    adapter: WooCommerceAdapter,
    settings: Settings,
) -> ReadinessReport:
    """Проверяет готовность конкретной карточки к публикации в WooCommerce."""
    card = versioning.get_latest_card(session, card_id)
    draft = build_listing_draft_from_card(session, card, settings)
    return adapter.readiness(draft, current_card_version=card.version)


def publish_card(
    session: Session,
    card_id: UUID,
    adapter: WooCommerceAdapter,
    settings: Settings,
    *,
    idempotency_key: str | None = None,
) -> CardPublicationResult:
    """Публикует одобренную карточку в WooCommerce и сохраняет итог в БД под advisory lock."""
    db_url = resolve_lock_database_url(session, settings.sync_database_url)
    with advisory_locks(db_url, [str(card_id)], scope="publish"):
        return _publish_card_locked(session, card_id, adapter, settings, idempotency_key=idempotency_key)


def _publish_card_locked(
    session: Session,
    card_id: UUID,
    adapter: WooCommerceAdapter,
    settings: Settings,
    *,
    idempotency_key: str | None = None,
) -> CardPublicationResult:
    card = versioning.get_latest_card(session, card_id)
    title = _card_title(card)

    if card.approval_status != ApprovalStatus.APPROVED.value:
        return CardPublicationResult(
            card_id=card.card_id,
            title=title,
            status=PublicationStatus.FAILED,
            marketplace_id=adapter.marketplace_id,
            error_code="CARD_NOT_APPROVED",
            error_message="Публикация доступна только для одобренных карточек (APPROVED).",
        )

    draft = build_listing_draft_from_card(session, card, settings)
    key = idempotency_key or f"woocommerce:{card.card_id}:v{card.version}:{card.fingerprint[:16]}"
    images = load_card_images(session, card, settings) if adapter.is_connected else []
    publish_result = adapter.publish(
        draft,
        idempotency_key=key,
        current_card_version=card.version,
        images=images,
    )

    if publish_result.error_code == MarketplaceErrorCode.CONNECTION_REQUIRED.value:
        return CardPublicationResult(
            card_id=card.card_id,
            title=title,
            status=PublicationStatus.FAILED,
            marketplace_id=adapter.marketplace_id,
            sku=draft.sku,
            error_code=publish_result.error_code,
            error_message=publish_result.message or "Подключение к магазину WooCommerce не настроено.",
            issues=publish_result.issues,
        )

    row = _upsert_publication_record(
        session,
        card=card,
        draft=draft,
        result=publish_result,
        idempotency_key=key,
    )
    return _publication_row_to_result(
        row,
        card_id=card.card_id,
        title=title,
        issues=publish_result.issues,
        warnings=publish_result.warnings,
    )


def publish_cards_bulk(
    session: Session,
    card_ids: list[UUID],
    adapter: WooCommerceAdapter,
    settings: Settings,
) -> BulkCardPublishResult:
    """Публикует выбранные карточки по очереди и возвращает сводку итогов."""
    results: list[CardPublicationResult] = []
    for card_id in card_ids:
        try:
            item = publish_card(session, card_id, adapter, settings)
        except AppError as exc:
            item = CardPublicationResult(
                card_id=card_id,
                status=PublicationStatus.FAILED,
                marketplace_id=adapter.marketplace_id,
                error_code=exc.code,
                error_message=exc.message,
            )
        results.append(item)

    published = sum(1 for item in results if item.status == PublicationStatus.PUBLISHED)
    unconfirmed = sum(1 for item in results if item.status == PublicationStatus.UNCONFIRMED)
    failed = len(results) - published - unconfirmed
    return BulkCardPublishResult(
        total=len(results),
        published=published,
        unconfirmed=unconfirmed,
        failed=failed,
        results=results,
    )


def refresh_card_publication(
    session: Session,
    card_id: UUID,
    adapter: WooCommerceAdapter,
) -> CardPublicationResult:
    """Выполняет read-back сверку последней публикации карточки в WooCommerce."""
    card = versioning.get_latest_card(session, card_id)
    title = _card_title(card)
    card_version_ids = select(ProductCard.id).where(ProductCard.card_id == card.card_id)
    row = (
        session.execute(
            select(MarketplacePublication)
            .where(
                MarketplacePublication.product_card_id.in_(card_version_ids),
                MarketplacePublication.adapter_key == "woocommerce",
            )
            .order_by(MarketplacePublication.updated_at.desc())
        )
        .scalars()
        .first()
    )
    if row is None:
        return CardPublicationResult(
            card_id=card.card_id,
            title=title,
            status=PublicationStatus.NOT_SUBMITTED,
            marketplace_id=adapter.marketplace_id,
        )

    snapshot = adapter.get_publication(
        PublicationRef(
            sku=row.external_item_id,
            external_id=row.external_listing_id,
            marketplace_id=row.marketplace_id,
        )
    )
    row.publication_status = snapshot.status.value
    if snapshot.listing_id:
        row.external_listing_id = snapshot.listing_id
    response_payload = dict(row.response_payload or {})
    response_payload["confirmed_via_readback"] = snapshot.status == PublicationStatus.PUBLISHED
    response_payload["checked_at"] = (snapshot.checked_at or datetime.now(UTC)).isoformat()
    if snapshot.listing_url:
        response_payload["listing_url"] = snapshot.listing_url
    if snapshot.listing_id:
        response_payload["admin_url"] = adapter.admin_product_url(snapshot.listing_id)
    row.response_payload = response_payload
    if snapshot.status == PublicationStatus.PUBLISHED:
        row.error_details = {}
    card.publication_status = snapshot.status.value
    session.commit()
    session.refresh(row)
    return _publication_row_to_result(row, card_id=card.card_id, title=title)


def get_job_publications(session: Session, job_id: UUID) -> list[CardPublicationResult]:
    """Возвращает последние записи публикаций по всем карточкам задачи."""
    all_cards = list(
        session.execute(
            select(ProductCard).where(
                ProductCard.processing_job_id == job_id,
                ProductCard.is_latest.is_(True),
            )
        ).scalars()
    )
    card_id_by_pk: dict[UUID, UUID] = {card.id: card.card_id for card in all_cards}
    titles: dict[UUID, str | None] = {}
    for card in all_cards:
        if card.is_latest or card.card_id not in titles:
            titles[card.card_id] = _card_title(card)

    rows = list(
        session.execute(
            select(MarketplacePublication)
            .where(
                MarketplacePublication.processing_job_id == job_id,
                MarketplacePublication.adapter_key == "woocommerce",
            )
            .order_by(MarketplacePublication.updated_at.desc())
        ).scalars()
    )
    latest_by_card: dict[UUID, MarketplacePublication] = {}
    for row in rows:
        logical_card_id = card_id_by_pk.get(row.product_card_id)
        if logical_card_id is not None:
            latest_by_card.setdefault(logical_card_id, row)
    return [
        _publication_row_to_result(row, card_id=card_id, title=titles.get(card_id))
        for card_id, row in latest_by_card.items()
    ]
