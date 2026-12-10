"""Сервис публикации одобренных карточек в eBay Sandbox и фиксации результатов в БД."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
import re
from typing import Any
from urllib.parse import urlsplit
from uuid import UUID

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.errors import AppError
from app.marketplace.base import (
    ListingDraft,
    ListingPolicies,
    MarketplaceApiError,
    MarketplaceErrorCode,
    PublicationRef,
    PublishResult,
    ReadinessIssue,
    ReadinessReport,
    compute_fingerprint,
)
from app.marketplace.ebay.adapter import EbayMarketplaceAdapter
from app.marketplace.ebay.readiness import MAX_TITLE_LENGTH
from app.models import MarketplacePublication, ProductCard, ProductMedia
from app.schemas.enums import ApprovalStatus, PublicationStatus
from app.services import card_versioning as versioning
from app.services.s3 import S3StorageService

_SKU_SANITIZE_RE = re.compile(r"[^A-Za-z0-9_-]+")

# Приоритет локалей по площадке eBay
_MARKETPLACE_LOCALE_PREFERENCE: dict[str, tuple[str, ...]] = {
    "EBAY_US": ("en", "ru", "zh-CN"),
    "EBAY_GB": ("en", "ru", "zh-CN"),
    "EBAY_AU": ("en", "ru", "zh-CN"),
    "EBAY_CA": ("en", "ru", "zh-CN"),
}


class CardPublicationResult(BaseModel):
    """Итог публикации или актуальный статус карточки на eBay Sandbox."""

    card_id: UUID
    title: str | None = None
    status: PublicationStatus
    confirmed_via_readback: bool = False
    listing_id: str | None = None
    listing_url: str | None = None
    offer_id: str | None = None
    sku: str | None = None
    marketplace_id: str = "EBAY_US"
    error_code: str | None = None
    error_message: str | None = None
    issues: list[ReadinessIssue] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    updated_at: datetime | None = None


class BulkCardPublishResult(BaseModel):
    """Сводка массовой публикации карточек на eBay Sandbox."""

    total: int
    published: int
    unconfirmed: int
    failed: int
    results: list[CardPublicationResult] = Field(default_factory=list)


def build_sandbox_listing_url(listing_id: str | None) -> str | None:
    """Формирует URL опубликованного листинга на eBay Sandbox."""
    cleaned = (listing_id or "").strip()
    if not cleaned:
        return None
    return f"https://www.sandbox.ebay.com/itm/{cleaned}"


def _sanitize_sku(raw: str | None, card_id: UUID) -> str:
    """Нормализует SKU под ограничения eBay (`A-Z a-z 0-9 - _`, до 50 символов)."""
    candidate = _SKU_SANITIZE_RE.sub("-", (raw or "").strip()).strip("-_")
    if not candidate:
        candidate = f"CARD-{str(card_id).replace('-', '')[:16]}"
    return candidate[:50]


def _pick_locale(locales: list[dict[str, Any]], marketplace_id: str) -> dict[str, Any] | None:
    """Выбирает наиболее подходящую локаль карточки для целевой площадки eBay."""
    preferred = _MARKETPLACE_LOCALE_PREFERENCE.get(marketplace_id, ("en", "ru", "zh-CN"))
    by_code = {str(item.get("locale")): item for item in locales if item.get("locale")}
    for code in preferred:
        item = by_code.get(code)
        if item and (item.get("title") or item.get("description")):
            return item
    for item in locales:
        if item.get("title") or item.get("description"):
            return item
    return locales[0] if locales else None


def _truncate_title(raw: str) -> str:
    """Обрезает заголовок до 80 символов (лимит eBay) по границе слова, если возможно."""
    cleaned = " ".join(raw.split())
    if len(cleaned) <= MAX_TITLE_LENGTH:
        return cleaned
    cut = cleaned[:MAX_TITLE_LENGTH].rsplit(" ", 1)[0].strip()
    return cut if len(cut) >= 20 else cleaned[:MAX_TITLE_LENGTH].strip()


def _parse_price(
    payload: dict[str, Any],
    chosen_locale: dict[str, Any] | None,
    marketplace_id: str,
) -> tuple[Decimal | None, str]:
    """Извлекает цену и валюту (учитывая конвертацию из `price_display` для площадки)."""
    default_currency = "USD" if marketplace_id == "EBAY_US" else "USD"
    price_obj = payload.get("price")
    if not isinstance(price_obj, dict):
        return None, default_currency
    raw_amount = price_obj.get("amount")
    raw_currency = str(price_obj.get("currency") or default_currency).strip().upper()
    # Если для выбранной локали есть конвертированная цена в нужную валюту — используем её для EBAY_US
    if chosen_locale and marketplace_id == "EBAY_US" and raw_currency != "USD":
        fields = chosen_locale.get("fields") or {}
        price_display = fields.get("price_display") if isinstance(fields, dict) else None
        converted = price_display.get("converted") if isinstance(price_display, dict) else None
        if isinstance(converted, dict) and converted.get("currency") == "USD" and converted.get("amount") is not None:
            raw_amount = converted["amount"]
            raw_currency = "USD"
    if raw_amount is None or str(raw_amount).strip() == "":
        return None, raw_currency or default_currency
    try:
        parsed = Decimal(str(raw_amount)).quantize(Decimal("0.01"))
    except InvalidOperation, ValueError:
        return None, raw_currency or default_currency
    return parsed, raw_currency or default_currency


def _collect_image_urls(
    session: Session,
    card: ProductCard,
    settings: Settings,
) -> list[str]:
    """Собирает упорядоченные публичные HTTPS URL изображений карточки (без исключённых)."""
    media_cfg = card.payload.get("media") if isinstance(card.payload, dict) else None
    urls: list[str] = []
    if isinstance(media_cfg, dict):
        external = media_cfg.get("external_urls")
        if isinstance(external, list):
            for item in external:
                text = str(item).strip()
                if text and text not in urls:
                    urls.append(text)

    if card.product_id is None:
        return urls

    rows = list(
        session.execute(
            select(ProductMedia).where(ProductMedia.product_id == card.product_id).order_by(ProductMedia.created_at)
        ).scalars()
    )
    if not rows:
        return urls

    excluded = set((media_cfg or {}).get("excluded") or []) if isinstance(media_cfg, dict) else set()
    primary = str((media_cfg or {}).get("primary") or "") if isinstance(media_cfg, dict) else ""

    ordered_rows = [row for row in rows if str(row.id) not in excluded]
    ordered_rows.sort(key=lambda row: 0 if str(row.id) == primary else 1)

    # Публичные ссылки для eBay можно строить только если endpoint использует HTTPS и не является локальным.
    endpoint = (settings.s3_public_endpoint_url or settings.s3_endpoint_url or "").strip()
    parsed = urlsplit(endpoint)
    if parsed.scheme == "https" and parsed.hostname not in {"", "localhost", "127.0.0.1", "minio", "s3"}:
        s3 = S3StorageService(settings)
        for row in ordered_rows:
            signed = s3.presigned_get_url(bucket=settings.s3_storage_bucket, key=row.storage_key)
            if signed not in urls:
                urls.append(signed)

    return urls


def _collect_aspects(fields: dict[str, Any], brand: str | None) -> dict[str, list[str]]:
    """Формирует aspects eBay из бренда и атрибутов карточки."""
    aspects: dict[str, list[str]] = {}
    if brand:
        aspects["Brand"] = [brand]
    attributes = fields.get("attributes")
    if isinstance(attributes, dict):
        for key, value in attributes.items():
            name = str(key).strip()
            cleaned = "" if value is None else str(value).strip()
            if name and cleaned and name not in aspects:
                aspects[name] = [cleaned]
    return aspects


def _enrich_from_sandbox_account(
    adapter: EbayMarketplaceAdapter,
    *,
    marketplace_id: str,
    title: str,
    category_id: str | None,
    policies: ListingPolicies,
    location_key: str | None,
) -> tuple[str | None, ListingPolicies, str | None]:
    """Подставляет дефолтные политики, склад и категорию из подключённого Sandbox-аккаунта."""
    if not adapter.is_connected:
        return category_id, policies, location_key

    resolved_policies = policies.model_copy()
    if not (
        resolved_policies.fulfillment_policy_id
        and resolved_policies.payment_policy_id
        and resolved_policies.return_policy_id
    ):
        try:
            account_policies = adapter.account.policies(marketplace_id)
            if not resolved_policies.fulfillment_policy_id and account_policies.fulfillment:
                resolved_policies.fulfillment_policy_id = next(iter(account_policies.fulfillment))
            if not resolved_policies.payment_policy_id and account_policies.payment:
                resolved_policies.payment_policy_id = next(iter(account_policies.payment))
            if not resolved_policies.return_policy_id and account_policies.returns:
                resolved_policies.return_policy_id = next(iter(account_policies.returns))
        except MarketplaceApiError:
            pass

    resolved_location = location_key
    if not resolved_location:
        try:
            for loc in adapter.account.inventory_locations():
                key = str(loc.get("merchantLocationKey") or "").strip()
                if key:
                    resolved_location = key
                    break
        except MarketplaceApiError:
            pass

    resolved_category = category_id
    if not resolved_category and title:
        try:
            suggestions = adapter.taxonomy.category_suggestions(title, marketplace_id)
            if suggestions:
                resolved_category = suggestions[0].category_id
        except MarketplaceApiError:
            pass

    return resolved_category, resolved_policies, resolved_location


def build_listing_draft_from_card(
    session: Session,
    card: ProductCard,
    settings: Settings,
    *,
    adapter: EbayMarketplaceAdapter | None = None,
) -> ListingDraft:
    """Преобразует актуальную `ProductCard` в `ListingDraft` для проверки и публикации в eBay Sandbox."""
    marketplace_id = settings.ebay_sandbox_marketplace_id
    payload = card.payload if isinstance(card.payload, dict) else {}
    raw_fields = payload.get("fields")
    fields: dict[str, Any] = dict(raw_fields) if isinstance(raw_fields, dict) else {}
    raw_marketplace = payload.get("marketplace")
    raw_ebay_meta = raw_marketplace.get("ebay") if isinstance(raw_marketplace, dict) else {}
    ebay_meta: dict[str, Any] = dict(raw_ebay_meta) if isinstance(raw_ebay_meta, dict) else {}

    locales = [versioning.locale_to_dict(row) for row in versioning.list_locales(session, card)]
    chosen_locale = _pick_locale(locales, marketplace_id)

    raw_title = (
        str((chosen_locale or {}).get("title") or "").strip()
        or str(fields.get("title") or "").strip()
        or f"Product {card.card_id}"
    )
    title = _truncate_title(raw_title)
    description = (
        str((chosen_locale or {}).get("description") or "").strip()
        or str(fields.get("description") or "").strip()
        or title
    )

    sku_raw = str(ebay_meta.get("sku") or fields.get("sku") or fields.get("source_product_code") or "").strip()
    sku = _sanitize_sku(sku_raw, card.card_id)

    brand = str(fields.get("brand") or "").strip() or None
    mpn = str(fields.get("model_code") or "").strip() or None
    gtin = str(fields.get("gtin") or "").strip() or None
    condition = str(ebay_meta.get("condition") or fields.get("condition") or "NEW").strip().upper()

    raw_qty = ebay_meta.get("quantity") if ebay_meta.get("quantity") is not None else fields.get("quantity")
    try:
        quantity = int(raw_qty) if raw_qty is not None else 1
    except TypeError, ValueError:
        quantity = 1
    if quantity < 1:
        quantity = 1

    price, currency = _parse_price(payload, chosen_locale, marketplace_id)
    price_confirmed = price is not None and card.approval_status == ApprovalStatus.APPROVED.value

    raw_category = str(ebay_meta.get("category_id") or "").strip()
    if not raw_category and card.category_code and card.category_code.strip().isdigit():
        raw_category = card.category_code.strip()
    category_id: str | None = raw_category or None

    policies_cfg = ebay_meta.get("policies")
    raw_policies: dict[str, Any] = dict(policies_cfg) if isinstance(policies_cfg, dict) else {}
    policies = ListingPolicies(
        fulfillment_policy_id=raw_policies.get("fulfillment_policy_id"),
        payment_policy_id=raw_policies.get("payment_policy_id"),
        return_policy_id=raw_policies.get("return_policy_id"),
    )
    location_key = str(ebay_meta.get("merchant_location_key") or "").strip() or None

    if adapter is not None:
        category_id, policies, location_key = _enrich_from_sandbox_account(
            adapter,
            marketplace_id=marketplace_id,
            title=title,
            category_id=category_id,
            policies=policies,
            location_key=location_key,
        )

    image_urls = _collect_image_urls(session, card, settings)
    aspects = _collect_aspects(fields, brand)

    draft = ListingDraft(
        marketplace_id=marketplace_id,
        sku=sku,
        title=title,
        description=description,
        category_id=category_id,
        condition=condition,
        brand=brand,
        mpn=mpn,
        gtin=gtin,
        aspects=aspects,
        price=price,
        currency=currency,
        price_confirmed=price_confirmed,
        quantity=quantity,
        image_urls=image_urls,
        policies=policies,
        merchant_location_key=location_key,
        content_language="en-US" if marketplace_id == "EBAY_US" else "en-US",
        card_version=card.version,
        approved_fingerprint=None,
    )
    if card.approval_status == ApprovalStatus.APPROVED.value:
        draft = draft.model_copy(update={"approved_fingerprint": compute_fingerprint(draft)})
    return draft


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
    """Преобразует ORM-запись `MarketplacePublication` в понятный ответ для API/UI."""
    response = row.response_payload if isinstance(row.response_payload, dict) else {}
    error = row.error_details if isinstance(row.error_details, dict) else {}
    status = PublicationStatus(row.publication_status)
    return CardPublicationResult(
        card_id=card_id,
        title=title,
        status=status,
        confirmed_via_readback=bool(response.get("confirmed_via_readback", status == PublicationStatus.PUBLISHED)),
        listing_id=row.external_listing_id,
        listing_url=build_sandbox_listing_url(row.external_listing_id),
        offer_id=row.external_offer_id,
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
    adapter: EbayMarketplaceAdapter,
    settings: Settings,
) -> ReadinessReport:
    """Проверяет готовность конкретной карточки к публикации на eBay Sandbox."""
    card = versioning.get_latest_card(session, card_id)
    draft = build_listing_draft_from_card(session, card, settings, adapter=adapter)
    return adapter.readiness(draft, current_card_version=card.version)


def publish_card_to_ebay(
    session: Session,
    card_id: UUID,
    adapter: EbayMarketplaceAdapter,
    settings: Settings,
    *,
    idempotency_key: str | None = None,
) -> CardPublicationResult:
    """Публикует одобренную карточку на eBay Sandbox и сохраняет итог в БД."""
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

    draft = build_listing_draft_from_card(session, card, settings, adapter=adapter)
    key = idempotency_key or f"ebay:{card.card_id}:v{card.version}:{card.fingerprint[:16]}"
    publish_result = adapter.publish(draft, idempotency_key=key, current_card_version=card.version)

    if publish_result.error_code == MarketplaceErrorCode.CONNECTION_REQUIRED.value:
        return CardPublicationResult(
            card_id=card.card_id,
            title=title,
            status=PublicationStatus.FAILED,
            marketplace_id=adapter.marketplace_id,
            sku=draft.sku,
            error_code=publish_result.error_code,
            error_message=publish_result.message
            or "Подключение к eBay Sandbox не настроено (нужны ключи приложения и EBAY_SANDBOX_REFRESH_TOKEN).",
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
    adapter: EbayMarketplaceAdapter,
    settings: Settings,
) -> BulkCardPublishResult:
    """Публикует выбранные карточки по очереди и возвращает сводку итогов."""
    results: list[CardPublicationResult] = []
    for card_id in card_ids:
        try:
            item = publish_card_to_ebay(session, card_id, adapter, settings)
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
    adapter: EbayMarketplaceAdapter,
) -> CardPublicationResult:
    """Выполняет read-back сверку последней публикации карточки на eBay Sandbox."""
    card = versioning.get_latest_card(session, card_id)
    title = _card_title(card)
    card_version_ids = select(ProductCard.id).where(ProductCard.card_id == card.card_id)
    row = (
        session.execute(
            select(MarketplacePublication)
            .where(
                MarketplacePublication.product_card_id.in_(card_version_ids),
                MarketplacePublication.adapter_key == "ebay",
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
            offer_id=row.external_offer_id,
            marketplace_id=row.marketplace_id,
        )
    )
    row.publication_status = snapshot.status.value
    if snapshot.listing_id:
        row.external_listing_id = snapshot.listing_id
    if snapshot.offers and not row.external_offer_id:
        offer_id = snapshot.offers[0].get("offer_id")
        if offer_id:
            row.external_offer_id = str(offer_id)
    response_payload = dict(row.response_payload or {})
    response_payload["confirmed_via_readback"] = snapshot.status == PublicationStatus.PUBLISHED
    response_payload["checked_at"] = (snapshot.checked_at or datetime.now(UTC)).isoformat()
    row.response_payload = response_payload
    if snapshot.status == PublicationStatus.PUBLISHED:
        row.error_details = {}
    card.publication_status = snapshot.status.value
    session.commit()
    session.refresh(row)
    return _publication_row_to_result(row, card_id=card.card_id, title=title)


def get_job_publications(session: Session, job_id: UUID) -> list[CardPublicationResult]:
    """Возвращает последние записи публикаций по всем карточкам задачи."""
    all_cards = list(session.execute(select(ProductCard).where(ProductCard.processing_job_id == job_id)).scalars())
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
                MarketplacePublication.adapter_key == "ebay",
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
