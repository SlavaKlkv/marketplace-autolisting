"""Запросы счётчиков и подзапросов для административного API."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session
from sqlalchemy.sql import Select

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
