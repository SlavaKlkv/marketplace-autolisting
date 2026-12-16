"""Слияние дубликатов товаров в рамках одной задачи обработки."""

from __future__ import annotations

import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Product, ProductCard, ProductComponent, ProductMedia, ProductVariant
from app.services.job_pipeline.matching_media import _sync_target_cards_media

_FILLABLE_FIELDS = (
    "manufacturer_model_code",
    "brand_name",
    "manufacturer_name",
    "title_raw",
    "title_normalized",
    "source_product_code",
    "gtin",
    "source_price_amount",
    "source_price_currency",
)
_SYNTHETIC_CODE_RE = re.compile(r"(?:IMG|P)\d{4,}", re.IGNORECASE)


def _fill_scalar_fields(target: Product, duplicate: Product) -> None:
    """Дополняет пустые скалярные поля target значениями duplicate."""
    for field in _FILLABLE_FIELDS:
        if getattr(target, field) is None and getattr(duplicate, field) is not None:
            setattr(target, field, getattr(duplicate, field))
    if (
        target.source_product_code
        and _SYNTHETIC_CODE_RE.fullmatch(target.source_product_code)
        and duplicate.source_product_code
        and not _SYNTHETIC_CODE_RE.fullmatch(duplicate.source_product_code)
    ):
        target.source_product_code = duplicate.source_product_code


def _merge_dict_field(target: Product, duplicate: Product, attr: str) -> None:
    """Сливает dict-поле (attributes/metadata): дописывает только отсутствующие ключи."""
    merged = dict(getattr(target, attr) or {})
    for key, value in (getattr(duplicate, attr) or {}).items():
        if key not in merged and value is not None:
            merged[key] = value
    setattr(target, attr, merged)


def _move_variants(session: Session, target: Product, duplicate: Product) -> None:
    """Переносит варианты duplicate к target, отбрасывая дубли по SKU."""
    existing_skus = {
        sku
        for sku in session.execute(
            select(ProductVariant.source_product_code).where(
                ProductVariant.product_id == target.id,
                ProductVariant.source_product_code.is_not(None),
            )
        ).scalars()
    }
    dup_variants = list(
        session.execute(select(ProductVariant).where(ProductVariant.product_id == duplicate.id)).scalars()
    )
    for variant in dup_variants:
        if variant.source_product_code is not None and variant.source_product_code in existing_skus:
            session.delete(variant)
            continue
        variant.product_id = target.id
        if variant.source_product_code is not None:
            existing_skus.add(variant.source_product_code)


def _move_components(session: Session, target: Product, duplicate: Product) -> None:
    """Переносит связи компонентов duplicate на target и удаляет самоссылки."""
    for component in session.execute(
        select(ProductComponent).where(
            (ProductComponent.parent_product_id == duplicate.id)
            | (ProductComponent.component_product_id == duplicate.id)
        )
    ).scalars():
        if component.parent_product_id == duplicate.id:
            component.parent_product_id = target.id
        if component.component_product_id == duplicate.id:
            component.component_product_id = target.id
        if component.parent_product_id == component.component_product_id:
            session.delete(component)


def _move_media(session: Session, target: Product, duplicate: Product) -> None:
    """Переносит медиа duplicate к target, помечая точные дубликаты."""
    target_hashes = {
        sha
        for sha in session.execute(
            select(ProductMedia.content_sha256).where(ProductMedia.product_id == target.id)
        ).scalars()
    }
    dup_media = list(session.execute(select(ProductMedia).where(ProductMedia.product_id == duplicate.id)).scalars())
    for media in dup_media:
        media.product_id = target.id
        if media.content_sha256 in target_hashes:
            media.is_exact_duplicate = True
        else:
            target_hashes.add(media.content_sha256)


def _update_latest_cards_facts(session: Session, target: Product) -> None:
    """Пересчитывает факты последних карточек target после слияния."""
    from app.services.card_versioning.regeneration import update_facts_for_card
    from app.services.job_pipeline.cards import facts_for_product

    for card in session.execute(
        select(ProductCard).where(ProductCard.product_id == target.id, ProductCard.is_latest.is_(True))
    ).scalars():
        merged_facts = facts_for_product(target, None)
        old_facts = dict(card.payload.get("facts") or {})
        patch = {key: value for key, value in merged_facts.items() if old_facts.get(key) != value}
        if patch:
            update_facts_for_card(session, card, patch, change_source="PRODUCT_MATCH")


def merge_products(session: Session, *, target: Product, duplicate: Product) -> Product:
    """Сливает duplicate в target: дополняет поля, переносит варианты, медиа и обновляет карточки."""
    if target.id == duplicate.id:
        return target
    if target.processing_job_id != duplicate.processing_job_id:
        raise ValueError("Cannot merge products from different processing jobs")

    _fill_scalar_fields(target, duplicate)
    _merge_dict_field(target, duplicate, "attributes")
    _merge_dict_field(target, duplicate, "source_metadata_raw")
    _move_variants(session, target, duplicate)
    _move_components(session, target, duplicate)
    _move_media(session, target, duplicate)
    session.flush()
    _sync_target_cards_media(session, target_id=target.id, duplicate_id=duplicate.id)
    _update_latest_cards_facts(session, target)
    session.delete(duplicate)
    session.flush()
    return target
