"""Слияние дубликатов товаров в рамках одной задачи обработки."""

from __future__ import annotations

import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Product, ProductCard, ProductComponent, ProductMedia, ProductVariant
from app.services.job_pipeline.matching_media import _sync_target_cards_media


def merge_products(session: Session, *, target: Product, duplicate: Product) -> Product:
    """Сливает duplicate в target: дополняет поля, переносит варианты, медиа и обновляет карточки."""
    if target.id == duplicate.id:
        return target
    if target.processing_job_id != duplicate.processing_job_id:
        raise ValueError("Cannot merge products from different processing jobs")

    for field in (
        "manufacturer_model_code",
        "brand_name",
        "manufacturer_name",
        "title_raw",
        "title_normalized",
        "source_product_code",
        "gtin",
        "source_price_amount",
        "source_price_currency",
    ):
        if getattr(target, field) is None and getattr(duplicate, field) is not None:
            setattr(target, field, getattr(duplicate, field))
    if (
        target.source_product_code
        and re.fullmatch(r"(?:IMG|P)\d{4,}", target.source_product_code, re.IGNORECASE)
        and duplicate.source_product_code
        and not re.fullmatch(r"(?:IMG|P)\d{4,}", duplicate.source_product_code, re.IGNORECASE)
    ):
        target.source_product_code = duplicate.source_product_code

    merged_attrs = dict(target.attributes or {})
    for key, value in (duplicate.attributes or {}).items():
        if key not in merged_attrs and value is not None:
            merged_attrs[key] = value
    target.attributes = merged_attrs

    merged_meta = dict(target.source_metadata_raw or {})
    for key, value in (duplicate.source_metadata_raw or {}).items():
        if key not in merged_meta and value is not None:
            merged_meta[key] = value
    target.source_metadata_raw = merged_meta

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
        else:
            variant.product_id = target.id
            if variant.source_product_code is not None:
                existing_skus.add(variant.source_product_code)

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

    session.flush()
    _sync_target_cards_media(session, target_id=target.id, duplicate_id=duplicate.id)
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
    session.delete(duplicate)
    session.flush()
    return target
