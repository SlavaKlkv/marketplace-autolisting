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
from app.services.job_pipeline.matching_constants import AUTO_MERGE_THRESHOLD, CONFLICT_THRESHOLD
from app.services.job_pipeline.matching_media import _sync_target_cards_media, choose_primary_media_id
from app.services.job_pipeline.matching_merge import merge_products
from app.services.job_pipeline.matching_scores import (
    _deterministic_score,
    _filename_match_score,
    _has_conflicting_exact_identity,
    _llm_match_candidate,
)

__all__ = [
    "MatchSummary",
    "choose_primary_media_id",
    "match_and_merge_job_products",
    "merge_products",
    "_sync_target_cards_media",
]


@dataclass(slots=True)
class MatchSummary:
    """Итоги кросс-документного сопоставления в рамках задачи."""

    auto_merged: int = 0
    conflicts: int = 0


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
            if score < AUTO_MERGE_THRESHOLD:
                soft_candidates.append(existing)

        if provider is not None and best_score < AUTO_MERGE_THRESHOLD:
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

        if best_match is None or best_score < CONFLICT_THRESHOLD:
            existing_products.append(new_prod)
            continue

        if best_score >= AUTO_MERGE_THRESHOLD:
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

        if best_match is None or best_score < CONFLICT_THRESHOLD:
            existing_products.append(new_prod)

    session.flush()
    return summary
