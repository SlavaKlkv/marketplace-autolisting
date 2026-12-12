"""Сборка `ListingDraft` из актуальной `ProductCard` для публикации в WooCommerce."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
import re
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.marketplace.base import ListingDraft, compute_fingerprint
from app.marketplace.readiness import MAX_TITLE_LENGTH
from app.models import ProductCard, ProductMedia
from app.schemas.enums import ApprovalStatus
from app.services import card_versioning as versioning

_SKU_SANITIZE_RE = re.compile(r"[^A-Za-z0-9_-]+")
_LOCALE_PREFERENCE: tuple[str, ...] = ("ru", "en", "zh-CN")


def _sanitize_sku(raw: str | None, card_id: UUID) -> str:
    """Нормализует SKU под формат WooCommerce (`A-Z a-z 0-9 - _`, до 64 символов)."""
    candidate = _SKU_SANITIZE_RE.sub("-", (raw or "").strip()).strip("-_")
    if not candidate:
        candidate = f"CARD-{str(card_id).replace('-', '')[:16]}"
    return candidate[:64]


def _pick_locale(
    locales: list[dict[str, Any]],
    *,
    preferred_locale: str | None = None,
) -> dict[str, Any] | None:
    """Выбирает приоритетную локаль: сначала `preferred_locale`, затем `ru` → `en` → `zh-CN`."""
    by_code = {str(item.get("locale")): item for item in locales if item.get("locale")}
    candidates = ([preferred_locale] if preferred_locale else []) + [
        code for code in _LOCALE_PREFERENCE if code != preferred_locale
    ]
    for code in candidates:
        item = by_code.get(code)
        if item and (item.get("title") or item.get("description")):
            return item
    for item in locales:
        if item.get("title") or item.get("description"):
            return item
    return locales[0] if locales else None


def _truncate_title(raw: str) -> str:
    """Обрезает заголовок до лимита магазина по границе слова."""
    cleaned = " ".join(raw.split())
    if len(cleaned) <= MAX_TITLE_LENGTH:
        return cleaned
    cut = cleaned[:MAX_TITLE_LENGTH].rsplit(" ", 1)[0].strip()
    return cut if len(cut) >= 20 else cleaned[:MAX_TITLE_LENGTH].strip()


def _parse_price(
    payload: dict[str, Any],
    locales: list[dict[str, Any]],
    store_currency: str,
) -> tuple[Decimal | None, str]:
    """Извлекает цену и при необходимости берёт пересчитанную сумму в валюту магазина."""
    target = store_currency.upper()
    price_obj = payload.get("price")
    if not isinstance(price_obj, dict):
        return None, target
    raw_amount = price_obj.get("amount")
    raw_currency = str(price_obj.get("currency") or target).strip().upper()

    if raw_currency != target:
        for loc in locales:
            fields = loc.get("fields")
            price_display = fields.get("price_display") if isinstance(fields, dict) else None
            converted = price_display.get("converted") if isinstance(price_display, dict) else None
            if (
                isinstance(converted, dict)
                and str(converted.get("currency") or "").upper() == target
                and converted.get("amount") is not None
            ):
                raw_amount = converted["amount"]
                raw_currency = target
                break

    if raw_amount is None or str(raw_amount).strip() == "":
        return None, raw_currency or target
    try:
        parsed = Decimal(str(raw_amount)).quantize(Decimal("0.01"))
    except InvalidOperation, ValueError:
        return None, raw_currency or target
    return parsed, raw_currency or target


def _collect_image_markers(session: Session, card: ProductCard) -> list[str]:
    """Собирает маркеры изображений (неисключённые фото) для отчёта readiness."""
    if card.product_id is None:
        return []
    media_cfg = card.payload.get("media") if isinstance(card.payload, dict) else None
    excluded = set((media_cfg or {}).get("excluded") or []) if isinstance(media_cfg, dict) else set()
    primary = str((media_cfg or {}).get("primary") or "") if isinstance(media_cfg, dict) else ""

    rows = list(
        session.execute(
            select(ProductMedia).where(ProductMedia.product_id == card.product_id).order_by(ProductMedia.created_at)
        ).scalars()
    )
    active = [row for row in rows if str(row.id) not in excluded]
    active.sort(key=lambda row: 0 if str(row.id) == primary else 1)
    return [f"/api/v1/cards/{card.card_id}/media/{row.id}/content" for row in active]


def _collect_attributes(fields: dict[str, Any]) -> dict[str, str]:
    """Собирает строковые характеристики товара для WooCommerce."""
    attrs: dict[str, str] = {}
    raw_attrs = fields.get("attributes")
    if isinstance(raw_attrs, dict):
        for key, value in raw_attrs.items():
            name = str(key).strip()
            cleaned = "" if value is None else str(value).strip()
            if name and cleaned:
                attrs[name] = cleaned
    return attrs


def build_listing_draft_from_card(
    session: Session,
    card: ProductCard,
    settings: Settings,
) -> ListingDraft:
    """Преобразует `ProductCard` в `ListingDraft` для проверки и публикации в WooCommerce."""
    store_currency = settings.woocommerce_currency.upper()
    payload = card.payload if isinstance(card.payload, dict) else {}
    raw_fields = payload.get("fields")
    fields: dict[str, Any] = dict(raw_fields) if isinstance(raw_fields, dict) else {}

    locales = [versioning.locale_to_dict(row) for row in versioning.list_locales(session, card)]
    raw_generation = payload.get("generation")
    generation: dict[str, Any] = raw_generation if isinstance(raw_generation, dict) else {}
    raw_preferred = payload.get("approved_locale") or generation.get("locale")
    preferred_locale = str(raw_preferred).strip() if isinstance(raw_preferred, str) and raw_preferred.strip() else None
    chosen_locale = _pick_locale(locales, preferred_locale=preferred_locale)

    raw_title = (
        str((chosen_locale or {}).get("title") or "").strip()
        or str(fields.get("title") or "").strip()
        or f"Товар {card.card_id}"
    )
    title = _truncate_title(raw_title)
    description = (
        str((chosen_locale or {}).get("description") or "").strip()
        or str(fields.get("description") or "").strip()
        or title
    )

    sku_raw = str(fields.get("sku") or fields.get("source_product_code") or "").strip()
    sku = _sanitize_sku(sku_raw, card.card_id)

    brand = str(fields.get("brand") or "").strip() or None
    mpn = str(fields.get("model_code") or "").strip() or None
    gtin = str(fields.get("gtin") or "").strip() or None

    raw_qty = fields.get("quantity")
    try:
        quantity = int(raw_qty) if raw_qty is not None else 1
    except TypeError, ValueError:
        quantity = 1
    if quantity < 0:
        quantity = 0

    price, currency = _parse_price(payload, locales, store_currency)
    price_confirmed = price is not None and card.approval_status == ApprovalStatus.APPROVED.value

    chosen_fields = chosen_locale.get("fields") if isinstance(chosen_locale, dict) else None
    locale_category = str(chosen_fields.get("category_path") or "").strip() if isinstance(chosen_fields, dict) else ""
    category_path = locale_category or (card.category_path or "").strip()

    draft = ListingDraft(
        marketplace_id="WOOCOMMERCE",
        sku=sku,
        title=title,
        description=description,
        category_id=card.category_code,
        categories=[category_path] if category_path else [],
        brand=brand,
        mpn=mpn,
        gtin=gtin,
        attributes=_collect_attributes(fields),
        price=price,
        currency=currency,
        price_confirmed=price_confirmed,
        quantity=quantity,
        image_urls=_collect_image_markers(session, card),
        card_version=card.version,
        approved_fingerprint=None,
    )
    if card.approval_status == ApprovalStatus.APPROVED.value:
        draft = draft.model_copy(update={"approved_fingerprint": compute_fingerprint(draft)})
    return draft
