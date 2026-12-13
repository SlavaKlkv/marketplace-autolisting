"""Запросы счётчиков и подзапросов для административного API."""

from __future__ import annotations

from collections import defaultdict
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session
from sqlalchemy.sql import Select

from app.api.v1.admin.schemas import AIModelUsageOut
from app.models import (
    AIUsageRecord,
    DocumentBlock,
    DocumentPage,
    FieldEvidence,
    PriceObservation,
    ProductCard,
    SourceDocument,
)


def source_document_ids_select(job_id: UUID) -> Select[Any]:
    """Подзапрос id исходных документов задачи (для pages/blocks)."""
    return select(SourceDocument.id).where(SourceDocument.processing_job_id == job_id)


def load_job_detail_counts(session: Session, job_id: UUID, *, issues_count: int) -> tuple[dict[str, int], int]:
    """Счётчики сущностей задачи одним round-trip; issues_count — из уже загруженного списка."""
    doc_ids = source_document_ids_select(job_id)
    job_filter = SourceDocument.processing_job_id == job_id
    row = session.execute(
        select(
            select(func.count()).select_from(SourceDocument).where(job_filter).scalar_subquery().label("documents"),
            select(func.count())
            .select_from(DocumentPage)
            .where(DocumentPage.source_document_id.in_(doc_ids))
            .scalar_subquery()
            .label("pages"),
            select(func.count())
            .select_from(DocumentBlock)
            .where(DocumentBlock.source_document_id.in_(doc_ids))
            .scalar_subquery()
            .label("blocks"),
            select(func.count())
            .select_from(FieldEvidence)
            .where(FieldEvidence.processing_job_id == job_id)
            .scalar_subquery()
            .label("evidence"),
            select(func.count())
            .select_from(PriceObservation)
            .where(PriceObservation.processing_job_id == job_id)
            .scalar_subquery()
            .label("prices"),
            select(func.count())
            .select_from(ProductCard)
            .where(ProductCard.processing_job_id == job_id, ProductCard.is_latest.is_(True))
            .scalar_subquery()
            .label("cards"),
            select(func.count())
            .select_from(AIUsageRecord)
            .where(AIUsageRecord.processing_job_id == job_id)
            .scalar_subquery()
            .label("ai_usage_calls"),
        )
    ).one()
    counts = {
        "documents": int(row.documents),
        "pages": int(row.pages),
        "blocks": int(row.blocks),
        "evidence": int(row.evidence),
        "prices": int(row.prices),
        "issues": issues_count,
        "cards": int(row.cards),
    }
    return counts, int(row.ai_usage_calls)


def load_job_ai_models(session: Session, job_id: UUID) -> list[AIModelUsageOut]:
    """Агрегирует расход AI-вызовов по паре (provider, model_id) для задачи."""
    records = session.execute(select(AIUsageRecord).where(AIUsageRecord.processing_job_id == job_id)).scalars()
    grouped: dict[tuple[str, str], list[AIUsageRecord]] = defaultdict(list)
    for record in records:
        grouped[(record.provider, record.model_id)].append(record)

    result: list[AIModelUsageOut] = []
    for (provider, model_id), items in grouped.items():
        calls = len(items)
        input_tokens = sum(int(item.input_tokens or 0) for item in items)
        output_tokens = sum(int(item.output_tokens or 0) for item in items)
        actual_total = Decimal(0)
        estimated_total = Decimal(0)
        currency_code = "USD"
        for item in items:
            if item.actual_amount is not None and item.actual_amount > 0:
                actual_total += Decimal(str(item.actual_amount))
                currency_code = item.currency_code
            elif item.estimated_amount is not None and item.estimated_amount > 0:
                estimated_total += Decimal(str(item.estimated_amount))
                currency_code = item.currency_code
        total_cost = actual_total + estimated_total
        is_paid = total_cost > 0
        result.append(
            AIModelUsageOut(
                provider=provider,
                model_id=model_id,
                calls=calls,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                is_paid=is_paid,
                cost_amount=total_cost if is_paid else None,
                cost_estimated=estimated_total > 0,
                currency_code=currency_code,
            )
        )
    result.sort(key=lambda item: (-item.calls, item.provider, item.model_id))
    return result
