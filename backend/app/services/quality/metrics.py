"""Метрики ProcessingQualityReport: покрытие, конфликты, карточки, issues, AI."""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.domain.card_fingerprint import to_jsonable
from app.errors import AppError, ErrorCategory
from app.models import (
    AIUsageRecord,
    DocumentBlock,
    DocumentPage,
    FieldEvidence,
    FieldReviewItem,
    PriceObservation,
    ProcessingIssue,
    ProcessingJob,
    ProductCard,
    ProductCardReview,
    ProductMatchCandidate,
    SourceDocument,
    UserClarification,
)
from app.schemas.enums import ApprovalStatus, AssociationStatus, ClarificationStatus
from app.services.quality.ai_usage import cost_per_approved_card, summarize_ai_usage

RATIO_QUANTUM = Decimal("0.0001")
_COMPLETED_PAGE_STATUSES = frozenset({"COMPLETED", "COMPLETED_WITH_ERRORS"})
_REQUIRED_CARD_FIELDS = ("title", "description")


def ratio(part: int, total: int) -> str | None:
    """Доля `part/total` строкой Decimal (4 знака); при пустой базе — None, а не 0 или 100%."""
    if total <= 0:
        return None
    return format((Decimal(part) / Decimal(total)).quantize(RATIO_QUANTUM, rounding=ROUND_HALF_UP), "f")


def _count(session: Session, model: Any, *conditions: Any) -> int:
    return int(session.execute(select(func.count()).select_from(model).where(*conditions)).scalar_one())


def _latest_cards(session: Session, processing_job_id: UUID) -> list[ProductCard]:
    return list(
        session.execute(
            select(ProductCard).where(
                ProductCard.processing_job_id == processing_job_id, ProductCard.is_latest.is_(True)
            )
        ).scalars()
    )


def _approved_review_keys(session: Session, processing_job_id: UUID) -> set[tuple[UUID, int, str]]:
    rows = session.execute(
        select(ProductCardReview.card_id, ProductCardReview.version, ProductCardReview.fingerprint)
        .join(ProductCard, ProductCardReview.product_card_id == ProductCard.id)
        .where(
            ProductCard.processing_job_id == processing_job_id,
            ProductCardReview.approval_status == ApprovalStatus.APPROVED.value,
        )
    ).all()
    return {(row.card_id, row.version, row.fingerprint) for row in rows}


def approved_cards_count(session: Session, processing_job_id: UUID, cards: list[ProductCard] | None = None) -> int:
    """Карточки с действующим подтверждением: статус APPROVED и review совпадает по версии и fingerprint."""
    latest = cards if cards is not None else _latest_cards(session, processing_job_id)
    reviews = _approved_review_keys(session, processing_job_id)
    return sum(
        1
        for card in latest
        if card.approval_status == ApprovalStatus.APPROVED.value
        and (card.card_id, card.version, card.fingerprint) in reviews
    )


def _issue_severity_counts(session: Session, processing_job_id: UUID) -> dict[str, int]:
    rows = session.execute(
        select(ProcessingIssue.severity, func.count())
        .where(ProcessingIssue.processing_job_id == processing_job_id)
        .group_by(ProcessingIssue.severity)
    ).all()
    return {str(severity): int(count) for severity, count in rows}


def compute_quality_metrics(session: Session, processing_job_id: UUID) -> dict[str, Any]:
    """Считает метрики покрытия, конфликтов, карточек и AI-стоимости по задаче."""
    metrics, _job = compute_quality_metrics_with_job(session, processing_job_id)
    return metrics


def compute_quality_metrics_with_job(session: Session, processing_job_id: UUID) -> tuple[dict[str, Any], ProcessingJob]:
    """Как `compute_quality_metrics`, но возвращает также загруженную задачу (без повторного get)."""
    job = session.get(ProcessingJob, processing_job_id)
    if job is None:
        raise AppError(
            code="JOB_NOT_FOUND",
            message="Задача не найдена.",
            category=ErrorCategory.BUSINESS_VALIDATION,
            http_status=404,
            retryable=False,
        )
    docs = select(SourceDocument.id).where(SourceDocument.processing_job_id == processing_job_id)
    pages_total = _count(session, DocumentPage, DocumentPage.source_document_id.in_(docs))
    pages_completed = _count(
        session,
        DocumentPage,
        DocumentPage.source_document_id.in_(docs),
        DocumentPage.processing_status.in_(_COMPLETED_PAGE_STATUSES),
    )
    pages_failed = _count(
        session,
        DocumentPage,
        DocumentPage.source_document_id.in_(docs),
        DocumentPage.processing_status == "FAILED",
    )
    blocks_total = _count(session, DocumentBlock, DocumentBlock.source_document_id.in_(docs))
    evidence_total = _count(session, FieldEvidence, FieldEvidence.processing_job_id == processing_job_id)
    evidence_confirmed = _count(
        session,
        FieldEvidence,
        FieldEvidence.processing_job_id == processing_job_id,
        FieldEvidence.association_status == AssociationStatus.CONFIRMED.value,
    )
    cards = _latest_cards(session, processing_job_id)
    complete_cards = sum(
        1
        for card in cards
        if all((card.payload.get("fields") or {}).get(name) for name in _REQUIRED_CARD_FIELDS)
        and card.payload.get("price")
        and card.category_code
    )
    approved = approved_cards_count(session, processing_job_id, cards)
    statuses = [card.approval_status for card in cards]
    prices_total = _count(session, PriceObservation, PriceObservation.processing_job_id == processing_job_id)
    prices_scoped = _count(
        session,
        PriceObservation,
        PriceObservation.processing_job_id == processing_job_id,
        PriceObservation.scope_confirmed.is_(True),
    )
    severity_counts = _issue_severity_counts(session, processing_job_id)
    issues_total = sum(severity_counts.values())
    records = list(
        session.execute(select(AIUsageRecord).where(AIUsageRecord.processing_job_id == processing_job_id)).scalars()
    )
    usage = summarize_ai_usage(records, job.ai_budget_currency)
    metrics = to_jsonable(
        {
            "coverage": {
                "documents": _count(session, SourceDocument, SourceDocument.processing_job_id == processing_job_id),
                "pages_total": pages_total,
                "pages_completed": pages_completed,
                "pages_failed": pages_failed,
                "pages_coverage": ratio(pages_completed, pages_total),
                "blocks_total": blocks_total,
                "evidence_total": evidence_total,
                "evidence_confirmed": evidence_confirmed,
                "evidence_confirmed_ratio": ratio(evidence_confirmed, evidence_total),
                "prices_total": prices_total,
                "prices_scope_confirmed": prices_scoped,
                "prices_scope_ratio": ratio(prices_scoped, prices_total),
                "cards_complete": complete_cards,
                "cards_complete_ratio": ratio(complete_cards, len(cards)),
            },
            "conflicts": {
                "open_match_candidates": _count(
                    session,
                    ProductMatchCandidate,
                    ProductMatchCandidate.processing_job_id == processing_job_id,
                    ProductMatchCandidate.status == "OPEN",
                ),
                "rejected_evidence": _count(
                    session,
                    FieldEvidence,
                    FieldEvidence.processing_job_id == processing_job_id,
                    FieldEvidence.association_status == AssociationStatus.REJECTED.value,
                ),
                "unconfirmed_price_scope": prices_total - prices_scoped,
                "open_field_reviews": _count(
                    session,
                    FieldReviewItem,
                    FieldReviewItem.processing_job_id == processing_job_id,
                    FieldReviewItem.status == "PENDING",
                    FieldReviewItem.candidate_value.is_not(None),
                    FieldReviewItem.candidate_value != "",
                ),
                "open_clarifications": _count(
                    session,
                    UserClarification,
                    UserClarification.processing_job_id == processing_job_id,
                    UserClarification.status != ClarificationStatus.RESOLVED.value,
                ),
            },
            "cards": {
                "total": len(cards),
                "approved": approved,
                "pending": sum(1 for status in statuses if status == ApprovalStatus.PENDING.value),
                "rejected": sum(1 for status in statuses if status == ApprovalStatus.REJECTED.value),
                "stale_approvals": sum(1 for status in statuses if status == ApprovalStatus.APPROVED.value) - approved,
            },
            "issues": {
                "total": issues_total,
                "errors": severity_counts.get("ERROR", 0),
                "warnings": severity_counts.get("WARNING", 0),
            },
            "ai": {
                **usage.as_metrics(),
                "cost_per_approved_card": cost_per_approved_card(usage, approved),
            },
        }
    )
    return metrics, job
