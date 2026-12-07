"""ProcessingQualityReport: покрытие, конфликты, токены/стоимость AI и AI cost per approved card."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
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
    ProcessingQualityReport,
    ProductCard,
    ProductCardReview,
    ProductMatchCandidate,
    SourceDocument,
    UserClarification,
)
from app.schemas.enums import ApprovalStatus, AssociationStatus, ClarificationStatus

RATIO_QUANTUM = Decimal("0.0001")
COST_QUANTUM = Decimal("0.000001")
_COMPLETED_PAGE_STATUSES = frozenset({"COMPLETED", "COMPLETED_WITH_ERRORS"})
_REQUIRED_CARD_FIELDS = ("title", "description")


def ratio(part: int, total: int) -> str | None:
    """Доля `part/total` строкой Decimal (4 знака); при пустой базе — None, а не 0 или 100%."""
    if total <= 0:
        return None
    return format((Decimal(part) / Decimal(total)).quantize(RATIO_QUANTUM, rounding=ROUND_HALF_UP), "f")


@dataclass(slots=True)
class AIUsageSummary:
    """Свод по AIUsageRecord: стоимость делится на actual / estimated / unknown (без смешения)."""

    calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    tokens_unknown_calls: int = 0
    actual_amount: Decimal = Decimal(0)
    estimated_amount: Decimal = Decimal(0)
    actual_calls: int = 0
    estimated_calls: int = 0
    unknown_calls: int = 0
    currency: str = "USD"

    @property
    def cost_unknown(self) -> bool:
        """Есть вызовы без известной стоимости: итог неполный."""
        return self.unknown_calls > 0

    def as_metrics(self) -> dict[str, Any]:
        return {
            "calls": self.calls,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "tokens_unknown_calls": self.tokens_unknown_calls,
            "cost": {
                "actual": format(self.actual_amount, "f"),
                "estimated": format(self.estimated_amount, "f"),
                "unknown_calls": self.unknown_calls,
                "actual_calls": self.actual_calls,
                "estimated_calls": self.estimated_calls,
                "unknown": self.cost_unknown,
                "currency": self.currency,
            },
        }


def summarize_ai_usage(records: Iterable[Any], currency: str = "USD") -> AIUsageSummary:
    """Классифицирует вызовы: фактическая стоимость → actual; только оценка → estimated; иначе unknown.

    Запись в другой валюте нельзя сложить без курса — она считается unknown.
    """
    summary = AIUsageSummary(currency=currency)
    for record in records:
        summary.calls += 1
        if record.input_tokens is None and record.output_tokens is None:
            summary.tokens_unknown_calls += 1
        summary.input_tokens += int(record.input_tokens or 0)
        summary.output_tokens += int(record.output_tokens or 0)
        if record.currency_code != currency:
            summary.unknown_calls += 1
        elif record.actual_amount is not None:
            summary.actual_amount += Decimal(str(record.actual_amount))
            summary.actual_calls += 1
        elif record.estimated_amount is not None:
            summary.estimated_amount += Decimal(str(record.estimated_amount))
            summary.estimated_calls += 1
        else:
            summary.unknown_calls += 1
    return summary


def cost_per_approved_card(summary: AIUsageSummary, approved_cards: int) -> dict[str, Any]:
    """AI cost per approved card с явным основанием значения (actual / actual+estimated / неполно)."""
    if approved_cards <= 0:
        return {"value": None, "basis": "no_approved_cards", "approved_cards": 0, "currency": summary.currency}
    total = summary.actual_amount + summary.estimated_amount
    if summary.estimated_calls == 0:
        basis = "actual"
    else:
        basis = "actual_plus_estimated"
    if summary.cost_unknown:
        basis = "incomplete_unknown_costs"
    value = (total / approved_cards).quantize(COST_QUANTUM, rounding=ROUND_HALF_UP)
    return {
        "value": format(value, "f"),
        "basis": basis,
        "approved_cards": approved_cards,
        "currency": summary.currency,
    }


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


def approved_cards_count(session: Session, processing_job_id: UUID, cards: list[ProductCard] | None = None) -> int:
    """Карточки с действующим подтверждением: статус APPROVED и review совпадает по версии и fingerprint."""
    latest = cards if cards is not None else _latest_cards(session, processing_job_id)
    reviews = {
        (review.card_id, review.version, review.fingerprint)
        for review in session.execute(
            select(ProductCardReview).where(ProductCardReview.approval_status == ApprovalStatus.APPROVED.value)
        ).scalars()
    }
    return sum(
        1
        for card in latest
        if card.approval_status == ApprovalStatus.APPROVED.value
        and (card.card_id, card.version, card.fingerprint) in reviews
    )


def compute_quality_metrics(session: Session, processing_job_id: UUID) -> dict[str, Any]:
    """Считает метрики покрытия, конфликтов, карточек и AI-стоимости по задаче."""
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
    issues = list(
        session.execute(select(ProcessingIssue.severity).where(ProcessingIssue.processing_job_id == processing_job_id))
        .scalars()
        .all()
    )
    records = list(
        session.execute(select(AIUsageRecord).where(AIUsageRecord.processing_job_id == processing_job_id)).scalars()
    )
    usage = summarize_ai_usage(records, job.ai_budget_currency)
    return to_jsonable(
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
                "total": len(issues),
                "errors": sum(1 for severity in issues if severity == "ERROR"),
                "warnings": sum(1 for severity in issues if severity == "WARNING"),
            },
            "ai": {
                **usage.as_metrics(),
                "cost_per_approved_card": cost_per_approved_card(usage, approved),
            },
        }
    )


def build_quality_report(session: Session, processing_job_id: UUID) -> ProcessingQualityReport:
    """Считает метрики и сохраняет единственный отчёт задачи (идемпотентный upsert)."""
    metrics = compute_quality_metrics(session, processing_job_id)
    job = session.get(ProcessingJob, processing_job_id)
    assert job is not None
    cost = metrics["ai"]["cost"]
    report = session.execute(
        select(ProcessingQualityReport).where(ProcessingQualityReport.processing_job_id == processing_job_id)
    ).scalar_one_or_none()
    if report is None:
        report = ProcessingQualityReport(processing_job_id=processing_job_id)
        session.add(report)
    report.metrics = metrics
    report.ai_cost_actual = Decimal(cost["actual"]) if cost["actual_calls"] else None
    report.ai_cost_estimated = Decimal(cost["estimated"]) if cost["estimated_calls"] else None
    report.ai_cost_unknown = bool(cost["unknown"])
    report.ai_cost_currency = cost["currency"]
    report.approved_cards_count = int(metrics["cards"]["approved"])
    session.flush()
    return report
