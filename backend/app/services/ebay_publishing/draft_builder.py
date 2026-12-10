"""Сборка `ListingDraft` из актуальной `ProductCard` для проверки и публикации в eBay Sandbox."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
import re
from typing import Any
from urllib.parse import urlsplit
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.marketplace.base import (
    ListingDraft,
    ListingPolicies,
    MarketplaceApiError,
    compute_fingerprint,
)
from app.marketplace.ebay.adapter import EbayMarketplaceAdapter
from app.marketplace.ebay.readiness import MAX_TITLE_LENGTH
from app.models import ProductCard, ProductMedia
from app.schemas.enums import ApprovalStatus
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
