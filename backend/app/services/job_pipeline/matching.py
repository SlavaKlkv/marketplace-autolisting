"""Кросс-документное сопоставление товаров, слияние дублей и выбор главного медиа."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from hashlib import sha256
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import ProcessingJob, Product, ProductMatchCandidate, ProductMedia
from app.providers.usage import drain_provider_usage
from app.services.ai_budget import AIBudgetService
from app.services.clarification import create_clarification
from app.services.job_pipeline.matching_constants import (
    AUTO_MERGE_THRESHOLD,
    CONFLICT_THRESHOLD,
    PHOTO_AUTO_MERGE_THRESHOLD,
)
from app.services.job_pipeline.matching_media import _sync_target_cards_media, choose_primary_media_id
from app.services.job_pipeline.matching_merge import merge_products
from app.services.job_pipeline.matching_scores import (
    _deterministic_score,
    _exact_gtin_match,
    _exact_sku_match,
    _filename_match_score,
    _filename_series_match_score,
    _has_conflicting_exact_identity,
    _is_catalog_anchor,
    _is_photo_angle_pair,
    _is_photo_catalog_pair,
    _is_photo_invented_product,
    _is_synthetic_sku,
    _llm_match_candidate,
    _normalize_key,
)

__all__ = [
    "MatchSummary",
    "choose_primary_media_id",
    "collapse_exact_identity_duplicates",
    "match_and_merge_job_products",
    "merge_products",
    "_sync_target_cards_media",
]


@dataclass(slots=True)
class MatchSummary:
    """Итоги кросс-документного сопоставления в рамках задачи."""

    auto_merged: int = 0
    conflicts: int = 0
    identity_collapsed: int = 0


def _prefer_merge_target(products: list[Product]) -> Product:
    """Выбирает канонический товар: с ценой, затем более ранний."""

    def sort_key(product: Product) -> tuple[int, Any]:
        return (0 if product.source_price_amount is not None else 1, product.created_at)

    return sorted(products, key=sort_key)[0]


def _identity_group_key(product: Product) -> str | None:
    """Сильный ключ идентичности товара: GTIN или несинтетический SKU."""
    if product.gtin and _normalize_key(product.gtin):
        return f"gtin:{_normalize_key(product.gtin)}"
    if product.source_product_code and not _is_synthetic_sku(product.source_product_code):
        sku_key = _normalize_key(product.source_product_code)
        if sku_key:
            return f"sku:{sku_key}"
    return None


def collapse_exact_identity_duplicates(session: Session, *, job_id: UUID) -> int:
    """Схлопывает дубли с одинаковым GTIN или несинтетическим SKU до fuzzy-matching.

    Попарный match зависит от порядка `new_product_ids` и легко ломается на шумных
    model_code. Job-level collapse по сильной идентичности — обязательный предохранитель
    перед генерацией карточек.
    """
    products = list(
        session.execute(
            select(Product).where(Product.processing_job_id == job_id).order_by(Product.created_at)
        ).scalars()
    )
    groups: dict[str, list[Product]] = {}
    for product in products:
        key = _identity_group_key(product)
        if key is not None:
            groups.setdefault(key, []).append(product)

    merged = 0
    for group in groups.values():
        if len(group) < 2:
            continue
        # Перечитываем: предыдущие merge могли удалить участников другой группы.
        alive = [item for item in group if session.get(Product, item.id) is not None]
        if len(alive) < 2:
            continue
        target = _prefer_merge_target(alive)
        for duplicate in alive:
            if duplicate.id == target.id or session.get(Product, duplicate.id) is None:
                continue
            # Защита от случайного слияния разных SKU при коллизии нормализации GTIN/SKU.
            if not (_exact_sku_match(target, duplicate) or _exact_gtin_match(target, duplicate)):
                continue
            merge_products(session, target=target, duplicate=duplicate)
            merged += 1
    if merged:
        session.flush()
    return merged


def _best_deterministic_match(
    new_prod: Product,
    existing_products: list[Product],
    media_by_product: dict[UUID, list[str]],
) -> tuple[Product | None, Decimal, str, list[Product]]:
    """Лучшее детерминированное совпадение и soft-кандидаты ниже порога авто-слияния."""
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
            det = _filename_series_match_score(
                media_by_product.get(existing.id, []),
                media_by_product.get(new_prod.id, []),
            )
        if det is None:
            continue
        score, rationale = det
        if score > best_score:
            best_match = existing
            best_score = score
            best_rationale = rationale
        if score < AUTO_MERGE_THRESHOLD:
            soft_candidates.append(existing)
    return best_match, best_score, best_rationale, soft_candidates


def _apply_llm_match(
    session: Session,
    *,
    job_id: UUID,
    new_prod: Product,
    existing_products: list[Product],
    soft_candidates: list[Product],
    best_match: Product | None,
    best_score: Decimal,
    best_rationale: str,
    provider: Any | None,
) -> tuple[Product | None, Decimal, str]:
    """Если детерминированного совпадения мало, спрашивает LLM и учитывает расход."""
    if provider is None or best_score >= AUTO_MERGE_THRESHOLD:
        return best_match, best_score, best_rationale
    compatible_existing = [item for item in existing_products if not _has_conflicting_exact_identity(item, new_prod)]
    llm_pool = soft_candidates if soft_candidates else compatible_existing[:5]
    if not llm_pool:
        return best_match, best_score, best_rationale
    llm_result = _llm_match_candidate(provider, new_product=new_prod, candidates=llm_pool)
    budget = AIBudgetService(session)
    for usage in drain_provider_usage(provider):
        budget.log_usage(processing_job_id=job_id, operation="product_matching", usage=usage)
    if llm_result is not None and llm_result[1] > best_score:
        return llm_result
    return best_match, best_score, best_rationale


def _record_merge(
    session: Session,
    *,
    job_id: UUID,
    best_match: Product,
    new_prod: Product,
    best_score: Decimal,
    best_rationale: str,
    summary: MatchSummary,
    existing_products: list[Product],
) -> None:
    """Выполняет авто-слияние (с выбором канона) и обновляет список существующих товаров."""
    target, duplicate = best_match, new_prod
    # Каталог остаётся каноном: не схлопывать прайс/SKU в photo-stub.
    if _is_photo_invented_product(best_match) and _is_catalog_anchor(new_prod):
        target, duplicate = new_prod, best_match
    session.add(
        ProductMatchCandidate(
            processing_job_id=job_id,
            left_entity_type="product",
            left_entity_id=target.id,
            right_entity_type="product",
            right_entity_id=duplicate.id,
            status="AUTO_MERGED",
            score=best_score,
            rationale=best_rationale,
        )
    )
    merge_products(session, target=target, duplicate=duplicate)
    existing_products.append(target)
    summary.auto_merged += 1


def _record_conflict(
    session: Session,
    *,
    job_id: UUID,
    best_match: Product,
    new_prod: Product,
    best_score: Decimal,
    best_rationale: str,
    summary: MatchSummary,
    existing_products: list[Product],
) -> None:
    """Создаёт OPEN-кандидата и уточнение пользователю для похожих товаров."""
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
            f"Похожие товары «{left_label}» и «{right_label}» — объединить их в одну карточку или оставить разными?"
        ),
        question_params={"left": left_label, "right": right_label},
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


def product_document_id(product: Product) -> str | None:
    """Документ-источник товара из метаданных (`source_document_id` / `origin_image_document_id`)."""
    meta = product.source_metadata_raw if isinstance(product.source_metadata_raw, dict) else {}
    value = meta.get("source_document_id") or meta.get("origin_image_document_id")
    return str(value) if value else None


def match_and_merge_within_document(
    session: Session,
    *,
    job_id: UUID,
    document_id: UUID,
    new_product_ids: list[UUID],
    provider: Any | None = None,
) -> MatchSummary:
    """Сопоставление товаров **внутри одного документа** — работает всегда, без флага.

    Распознанные из одного файла дубли (одинаковый SKU/GTIN/название) сливаются в одну
    карточку, разные товары остаются раздельными. Ограничено товарами этого документа.
    """
    if not new_product_ids:
        return MatchSummary()
    doc_key = str(document_id)
    new_id_set = set(new_product_ids)
    all_products = list(
        session.execute(
            select(Product).where(Product.processing_job_id == job_id).order_by(Product.created_at)
        ).scalars()
    )
    same_document = [item for item in all_products if product_document_id(item) == doc_key]
    existing_products = [item for item in same_document if item.id not in new_id_set]
    new_products = [item for item in same_document if item.id in new_id_set]
    if not new_products or not existing_products:
        return MatchSummary()
    return _match_products(
        session,
        job_id=job_id,
        new_products=new_products,
        existing_products=existing_products,
        provider=provider,
        summary=MatchSummary(),
    )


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

    return _match_products(
        session,
        job_id=job_id,
        new_products=new_products,
        existing_products=existing_products,
        provider=provider,
        summary=summary,
    )


def _match_products(
    session: Session,
    *,
    job_id: UUID,
    new_products: list[Product],
    existing_products: list[Product],
    provider: Any | None,
    summary: MatchSummary,
) -> MatchSummary:
    media_by_product: dict[UUID, list[str]] = {}
    for media in session.execute(
        select(ProductMedia).where(ProductMedia.processing_job_id == job_id, ProductMedia.product_id.is_not(None))
    ).scalars():
        if media.product_id is not None:
            name = (media.metadata_json or {}).get("original_filename")
            if isinstance(name, str):
                media_by_product.setdefault(media.product_id, []).append(name)
    for new_prod in new_products:
        best_match, best_score, best_rationale, soft_candidates = _best_deterministic_match(
            new_prod, existing_products, media_by_product
        )
        best_match, best_score, best_rationale = _apply_llm_match(
            session,
            job_id=job_id,
            new_prod=new_prod,
            existing_products=existing_products,
            soft_candidates=soft_candidates,
            best_match=best_match,
            best_score=best_score,
            best_rationale=best_rationale,
            provider=provider,
        )
        if best_match is None or best_score < CONFLICT_THRESHOLD:
            existing_products.append(new_prod)
            continue
        merge_threshold = AUTO_MERGE_THRESHOLD
        if _is_photo_catalog_pair(best_match, new_prod) or _is_photo_angle_pair(best_match, new_prod):
            merge_threshold = PHOTO_AUTO_MERGE_THRESHOLD
        if best_score >= merge_threshold:
            _record_merge(
                session,
                job_id=job_id,
                best_match=best_match,
                new_prod=new_prod,
                best_score=best_score,
                best_rationale=best_rationale,
                summary=summary,
                existing_products=existing_products,
            )
        else:
            _record_conflict(
                session,
                job_id=job_id,
                best_match=best_match,
                new_prod=new_prod,
                best_score=best_score,
                best_rationale=best_rationale,
                summary=summary,
                existing_products=existing_products,
            )

    session.flush()
    return summary
