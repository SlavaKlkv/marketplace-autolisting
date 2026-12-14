"""Кросс-документное сопоставление товаров, слияние дублей и выбор главного медиа."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from hashlib import sha256
import re
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.logging_config import get_logger
from app.models import (
    ProcessingJob,
    Product,
    ProductCard,
    ProductComponent,
    ProductMatchCandidate,
    ProductMedia,
    ProductVariant,
)
from app.providers.usage import drain_provider_usage
from app.services.ai_budget import AIBudgetService
from app.services.clarification import create_clarification

logger = get_logger(__name__)

_AUTO_MERGE_THRESHOLD = Decimal("0.85")
_CONFLICT_THRESHOLD = Decimal("0.55")
_MEDIA_ROLE_PRIORITY: dict[str, int] = {
    "hero": 5,
    "main": 5,
    "front": 4,
    "angle": 3,
    "product": 3,
    "detail": 2,
    "kit_part": 2,
    "dimension_scheme": 1,
    "scheme": 1,
    "packaging": 1,
    "label": 0,
    "barcode": 0,
    "noise": -1,
}
_TOKEN_RE = re.compile(r"[a-zа-яё0-9]{2,}", re.IGNORECASE)


@dataclass(slots=True)
class MatchSummary:
    """Итоги кросс-документного сопоставления в рамках задачи."""

    auto_merged: int = 0
    conflicts: int = 0


def _media_sort_key(row: ProductMedia) -> tuple[int, int, int, Any]:
    """Ключ сортировки для выбора лучшего главного фото (больше — лучше, кроме created_at)."""
    not_dup = 0 if row.is_exact_duplicate else 1
    meta = row.metadata_json if isinstance(row.metadata_json, dict) else {}
    raw_role = str(meta.get("role") or meta.get("photo_role") or "").strip().lower()
    role_rank = _MEDIA_ROLE_PRIORITY.get(raw_role, 3 if not raw_role else 2)
    area = int(row.width or 0) * int(row.height or 0)
    return (not_dup, role_rank, area, row.created_at)


def choose_primary_media_id(media_rows: list[ProductMedia]) -> UUID | None:
    """Выбирает лучшее фото товара: не дубликат, приоритет роли hero/angle, максимальное разрешение."""
    if not media_rows:
        return None
    best = max(media_rows, key=lambda row: _media_sort_key(row)[:3])
    return best.id


def _normalize_key(value: str | None) -> str:
    """Нормализует строковый идентификатор для точного сопоставления."""
    if not value:
        return ""
    return re.sub(r"[^a-zа-яё0-9]+", "", value.strip().lower())


def _tokenize(value: str | None) -> set[str]:
    """Извлекает значимые токены из названия/описания товара."""
    if not value:
        return set()
    return {match.group(0).lower() for match in _TOKEN_RE.finditer(value)}


def _has_conflicting_exact_identity(left: Product, right: Product) -> bool:
    """Возвращает True, если у двух товаров заполнены и различаются точные идентификаторы."""
    if left.gtin and right.gtin and _normalize_key(left.gtin) != _normalize_key(right.gtin):
        return True
    if (
        left.manufacturer_model_code
        and right.manufacturer_model_code
        and _normalize_key(left.manufacturer_model_code) != _normalize_key(right.manufacturer_model_code)
    ):
        return True
    if (
        left.source_product_code
        and right.source_product_code
        and not re.fullmatch(r"(?:IMG|P)\d{4,}", left.source_product_code, re.IGNORECASE)
        and not re.fullmatch(r"(?:IMG|P)\d{4,}", right.source_product_code, re.IGNORECASE)
        and _normalize_key(left.source_product_code) != _normalize_key(right.source_product_code)
    ):
        return True
    return False


def _deterministic_score(left: Product, right: Product) -> tuple[Decimal, str] | None:
    """Детерминированная оценка совпадения двух товаров без вызова LLM."""
    if left.gtin and right.gtin and _normalize_key(left.gtin) != _normalize_key(right.gtin):
        return None
    if left.brand_name and right.brand_name and _normalize_key(left.brand_name) != _normalize_key(right.brand_name):
        return None
    if (
        left.manufacturer_model_code
        and right.manufacturer_model_code
        and _normalize_key(left.manufacturer_model_code) != _normalize_key(right.manufacturer_model_code)
    ):
        return None
    if left.gtin and right.gtin and _normalize_key(left.gtin) == _normalize_key(right.gtin):
        return Decimal("0.99"), "Exact GTIN match"
    if (
        left.source_product_code
        and right.source_product_code
        and not re.fullmatch(r"(?:IMG|P)\d{4,}", left.source_product_code, re.IGNORECASE)
        and _normalize_key(left.source_product_code) == _normalize_key(right.source_product_code)
    ):
        return Decimal("0.98"), "Exact source_product_code match"
    if (
        left.brand_name
        and right.brand_name
        and left.manufacturer_model_code
        and right.manufacturer_model_code
        and _normalize_key(left.brand_name) == _normalize_key(right.brand_name)
        and _normalize_key(left.manufacturer_model_code) == _normalize_key(right.manufacturer_model_code)
    ):
        return Decimal("0.96"), "Exact brand + model_code match"

    left_title = _normalize_key(left.title_normalized or left.title_raw)
    right_title = _normalize_key(right.title_normalized or right.title_raw)
    if left_title and right_title and left_title == right_title:
        return Decimal("0.75"), "Exact normalized title; identity needs confirmation"

    left_tokens = _tokenize(left.title_normalized or left.title_raw)
    right_tokens = _tokenize(right.title_normalized or right.title_raw)
    if left_tokens and right_tokens:
        union = left_tokens | right_tokens
        jaccard = len(left_tokens & right_tokens) / len(union)
        same_brand = bool(
            left.brand_name and right.brand_name and _normalize_key(left.brand_name) == _normalize_key(right.brand_name)
        )
        score = min(0.84, jaccard + (0.12 if same_brand else 0.0))
        if score >= 0.45:
            return Decimal(f"{score:.4f}"), f"Token overlap ({jaccard:.2f})"
    return None


def _filename_match_score(product: Product, filenames: list[str]) -> tuple[Decimal, str] | None:
    """Сопоставляет явный артикул товара с именем фотографии."""
    code = _normalize_key(product.source_product_code)
    if len(code) < 4 or re.fullmatch(r"(?:img|p)\d{4,}", code):
        return None
    for filename in filenames:
        stem = _normalize_key(filename.rsplit(".", 1)[0])
        if code in stem:
            return Decimal("0.95"), "SKU in image filename"
    return None


def _llm_match_candidate(
    provider: Any,
    *,
    new_product: Product,
    candidates: list[Product],
) -> tuple[Product, Decimal, str] | None:
    """Оценивает совпадение нового товара с кандидатами через LLM-провайдер."""
    if not candidates:
        return None
    candidate_by_id = {str(item.id): item for item in candidates}
    payload = {
        "new_product": {
            "id": str(new_product.id),
            "title": new_product.title_raw or new_product.title_normalized or "",
            "brand": new_product.brand_name or "",
            "sku": new_product.source_product_code or "",
            "model_code": new_product.manufacturer_model_code or "",
            "attributes": dict(new_product.attributes or {}),
        },
        "candidates": [
            {
                "id": str(item.id),
                "title": item.title_raw or item.title_normalized or "",
                "brand": item.brand_name or "",
                "sku": item.source_product_code or "",
                "model_code": item.manufacturer_model_code or "",
                "attributes": dict(item.attributes or {}),
            }
            for item in candidates[:5]
        ],
    }
    prompt = (
        "Compare `new_product` against `candidates` from the same processing job. "
        "Return JSON with keys: `matched_product_id` (string UUID or null), "
        "`confidence` (float 0..1), and `rationale` (short explanation). "
        "Use confidence >= 0.85 only if it is clearly the same product (e.g. another angle or matching spec/text). "
        "Use 0.55..0.84 when products look similar and need user confirmation."
    )
    try:
        response = provider.generate_structured(
            prompt=prompt,
            schema_name="ProductMatchDecision",
            payload=payload,
        )
    except Exception as exc:  # noqa: BLE001
        logger.warning("cross_doc_llm_match_failed", error=str(exc))
        return None
    if not isinstance(response, dict):
        return None
    matched_id = str(response.get("matched_product_id") or "").strip()
    matched = candidate_by_id.get(matched_id)
    if matched is None:
        return None
    try:
        confidence = Decimal(str(response.get("confidence", 0))).quantize(Decimal("0.0001"))
    except Exception:  # noqa: BLE001
        return None
    rationale = str(response.get("rationale") or "LLM match").strip()[:500]
    if not confidence.is_finite() or confidence < 0 or confidence > 1:
        return None
    if not any(
        (
            new_product.gtin and matched.gtin and _normalize_key(new_product.gtin) == _normalize_key(matched.gtin),
            new_product.source_product_code
            and matched.source_product_code
            and not re.fullmatch(r"(?:IMG|P)\d{4,}", new_product.source_product_code, re.IGNORECASE)
            and _normalize_key(new_product.source_product_code) == _normalize_key(matched.source_product_code),
        )
    ):
        confidence = min(confidence, Decimal("0.84"))
    return matched, confidence, rationale


def _sync_target_cards_media(session: Session, *, target_id: UUID, duplicate_id: UUID) -> None:
    """Синхронизирует карточки после слияния товаров и обновляет primary-медиа."""
    target_cards = list(
        session.execute(
            select(ProductCard).where(ProductCard.product_id == target_id, ProductCard.is_latest.is_(True))
        ).scalars()
    )
    duplicate_cards = (
        list(session.execute(select(ProductCard).where(ProductCard.product_id == duplicate_id)).scalars())
        if duplicate_id != target_id
        else []
    )
    if not target_cards and duplicate_cards:
        for card in duplicate_cards:
            card.product_id = target_id
        target_cards = [card for card in duplicate_cards if card.is_latest]
    elif target_cards and duplicate_cards:
        for card in duplicate_cards:
            card.is_latest = False
            card.product_id = target_id

    if not target_cards:
        return
    media_rows = list(
        session.execute(
            select(ProductMedia).where(ProductMedia.product_id == target_id).order_by(ProductMedia.created_at)
        ).scalars()
    )
    primary_id = choose_primary_media_id(media_rows)
    from app.services.card_versioning.queries import list_locales, locale_to_dict
    from app.services.card_versioning.versions import spawn_version

    for card in target_cards:
        payload = dict(card.payload or {})
        media_cfg = dict(payload.get("media") or {})
        excluded = list(media_cfg.get("excluded") or [])
        new_primary = str(primary_id) if primary_id is not None else None
        updated_media = {**media_cfg, "primary": new_primary, "excluded": excluded}
        if media_cfg.get("primary") == new_primary:
            continue
        payload["media"] = updated_media
        spawn_version(
            session,
            card,
            payload=payload,
            locales=[locale_to_dict(row) for row in list_locales(session, card)],
            change_source="MEDIA_MATCH",
            change_payload={"primary_media_id": new_primary},
        )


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


def match_and_merge_job_products(
    session: Session,
    *,
    job_id: UUID,
    new_product_ids: list[UUID],
    provider: Any | None = None,
) -> MatchSummary:
    """Симметрично сопоставляет новые товары с уже существующими в задаче."""
    summary = MatchSummary()
    if not new_product_ids:
        return summary

    session.execute(select(ProcessingJob.id).where(ProcessingJob.id == job_id).with_for_update()).first()

    new_id_set = set(new_product_ids)
    all_products = list(
        session.execute(
            select(Product).where(Product.processing_job_id == job_id).order_by(Product.created_at)
        ).scalars()
    )
    existing_products = [item for item in all_products if item.id not in new_id_set]
    new_products = [item for item in all_products if item.id in new_id_set]
    if not new_products:
        return summary
    media_by_product: dict[UUID, list[str]] = {}
    for media in session.execute(
        select(ProductMedia).where(ProductMedia.processing_job_id == job_id, ProductMedia.product_id.is_not(None))
    ).scalars():
        if media.product_id is not None:
            name = (media.metadata_json or {}).get("original_filename")
            if isinstance(name, str):
                media_by_product.setdefault(media.product_id, []).append(name)

    for new_prod in new_products:
        best_match: Product | None = None
        best_score = Decimal("0")
        best_rationale = ""
        soft_candidates: list[Product] = []

        for existing in existing_products:
            if existing.id == new_prod.id:
                continue
            det = _deterministic_score(existing, new_prod)
            if det is None:
                det = _filename_match_score(existing, media_by_product.get(new_prod.id, []))
            if det is None:
                det = _filename_match_score(new_prod, media_by_product.get(existing.id, []))
            if det is None:
                continue
            score, rationale = det
            if score > best_score:
                best_match = existing
                best_score = score
                best_rationale = rationale
            if score < _AUTO_MERGE_THRESHOLD:
                soft_candidates.append(existing)

        if provider is not None and best_score < _AUTO_MERGE_THRESHOLD:
            compatible_existing = [
                item for item in existing_products if not _has_conflicting_exact_identity(item, new_prod)
            ]
            llm_pool = soft_candidates if soft_candidates else compatible_existing[:5]
            if llm_pool:
                llm_result = _llm_match_candidate(provider, new_product=new_prod, candidates=llm_pool)
                budget = AIBudgetService(session)
                for usage in drain_provider_usage(provider):
                    budget.log_usage(processing_job_id=job_id, operation="product_matching", usage=usage)
                if llm_result is not None and llm_result[1] > best_score:
                    best_match, best_score, best_rationale = llm_result

        if best_match is None or best_score < _CONFLICT_THRESHOLD:
            existing_products.append(new_prod)
            continue

        if best_score >= _AUTO_MERGE_THRESHOLD:
            session.add(
                ProductMatchCandidate(
                    processing_job_id=job_id,
                    left_entity_type="product",
                    left_entity_id=best_match.id,
                    right_entity_type="product",
                    right_entity_id=new_prod.id,
                    status="AUTO_MERGED",
                    score=best_score,
                    rationale=best_rationale,
                )
            )
            merge_products(session, target=best_match, duplicate=new_prod)
            existing_products.append(best_match)
            summary.auto_merged += 1
        else:
            session.add(
                ProductMatchCandidate(
                    processing_job_id=job_id,
                    left_entity_type="product",
                    left_entity_id=best_match.id,
                    right_entity_type="product",
                    right_entity_id=new_prod.id,
                    status="OPEN",
                    score=best_score,
                    rationale=best_rationale,
                )
            )
            left_label = best_match.title_raw or best_match.title_normalized or str(best_match.id)
            right_label = new_prod.title_raw or new_prod.title_normalized or str(new_prod.id)
            create_clarification(
                session,
                processing_job_id=job_id,
                question_id="product-merge:" + sha256(f"{best_match.id}:{new_prod.id}".encode()).hexdigest()[:48],
                scope_type="product",
                scope_entity_ids=[str(best_match.id), str(new_prod.id)],
                target_field="product_merge",
                reason="SIMILAR_PRODUCTS_CONFLICT",
                question_text=(
                    f"Похожие товары «{left_label}» и «{right_label}» — "
                    "объединить их в одну карточку или оставить разными?"
                ),
                is_blocking=False,
                answer_options=[
                    {
                        "action": "merge",
                        "target_product_id": str(best_match.id),
                        "duplicate_product_id": str(new_prod.id),
                        "label": "Объединить в один товар",
                    },
                    {
                        "action": "keep_separate",
                        "label": "Оставить разными товарами",
                    },
                ],
            )
            summary.conflicts += 1
            existing_products.append(new_prod)

        if best_match is None or best_score < _CONFLICT_THRESHOLD:
            existing_products.append(new_prod)

    session.flush()
    return summary
