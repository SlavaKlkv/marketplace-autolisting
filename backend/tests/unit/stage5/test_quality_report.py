"""ProcessingQualityReport: покрытие, конфликты, actual/estimated/unknown стоимость и cost per approved card."""

from __future__ import annotations

from collections.abc import Callable
from decimal import Decimal
from types import SimpleNamespace
from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.errors import AppError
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
    ProductMatchCandidate,
    SourceDocument,
    UserClarification,
)
from app.schemas.enums import ApprovalStatus
from app.services import card_versioning as cv
from app.services.quality_report import (
    approved_cards_count,
    build_quality_report,
    compute_quality_metrics,
    cost_per_approved_card,
    ratio,
    summarize_ai_usage,
)


def _record(**kwargs: object) -> SimpleNamespace:
    base: dict[str, object] = {
        "input_tokens": 10,
        "output_tokens": 5,
        "currency_code": "USD",
        "actual_amount": None,
        "estimated_amount": None,
    }
    base.update(kwargs)
    return SimpleNamespace(**base)


def test_ratio_handles_empty_base() -> None:
    assert ratio(1, 3) == "0.3333"
    assert ratio(0, 0) is None


def test_ai_usage_separates_actual_estimated_unknown() -> None:
    summary = summarize_ai_usage(
        [
            _record(actual_amount=Decimal("0.5")),
            _record(estimated_amount=Decimal("0.25")),
            _record(),  # стоимость неизвестна
            _record(actual_amount=Decimal("9"), currency_code="EUR"),  # другая валюта → unknown
            _record(input_tokens=None, output_tokens=None, actual_amount=Decimal("0.5")),
        ]
    )
    assert (summary.actual_amount, summary.estimated_amount) == (Decimal("1.0"), Decimal("0.25"))
    assert (summary.actual_calls, summary.estimated_calls, summary.unknown_calls) == (2, 1, 2)
    assert summary.cost_unknown and summary.tokens_unknown_calls == 1
    assert (summary.input_tokens, summary.output_tokens) == (40, 20)
    metrics = summary.as_metrics()
    assert metrics["cost"]["unknown"] is True and metrics["cost"]["actual"] == "1.0"


def test_cost_per_approved_card_basis() -> None:
    actual = summarize_ai_usage([_record(actual_amount=Decimal("1"))])
    assert cost_per_approved_card(actual, 4) == {
        "value": "0.250000",
        "basis": "actual",
        "approved_cards": 4,
        "currency": "USD",
    }
    mixed = summarize_ai_usage([_record(actual_amount=Decimal("1")), _record(estimated_amount=Decimal("1"))])
    assert cost_per_approved_card(mixed, 2)["basis"] == "actual_plus_estimated"
    incomplete = summarize_ai_usage([_record(actual_amount=Decimal("1")), _record()])
    assert cost_per_approved_card(incomplete, 1)["basis"] == "incomplete_unknown_costs"
    assert cost_per_approved_card(actual, 0) == {
        "value": None,
        "basis": "no_approved_cards",
        "approved_cards": 0,
        "currency": "USD",
    }


def _seed_pipeline(session: Session, job: ProcessingJob) -> None:
    doc = SourceDocument(processing_job_id=job.id, original_filename="a.pdf", content_sha256="0" * 64, storage_key="k")
    session.add(doc)
    session.flush()
    pages = [
        DocumentPage(source_document_id=doc.id, page_number=i + 1, source_locator=f"p{i}", processing_status=status)
        for i, status in enumerate(["COMPLETED", "COMPLETED_WITH_ERRORS", "FAILED", "PENDING"])
    ]
    session.add_all(pages)
    session.add(
        DocumentBlock(
            source_document_id=doc.id,
            page_id=pages[0].id,
            block_family="TEXT",
            block_type="paragraph",
            source_locator="b",
        )
    )
    session.add_all(
        [
            FieldEvidence(processing_job_id=job.id, target_field="title", association_status="CONFIRMED"),
            FieldEvidence(processing_job_id=job.id, target_field="gtin", association_status="REJECTED"),
            FieldEvidence(processing_job_id=job.id, target_field="color", association_status="CANDIDATE"),
            PriceObservation(processing_job_id=job.id, scope_confirmed=True),
            PriceObservation(processing_job_id=job.id, scope_confirmed=False),
            ProcessingIssue(processing_job_id=job.id, scope_type="PAGE", severity="ERROR", code="E", message="m"),
            ProcessingIssue(processing_job_id=job.id, scope_type="PAGE", severity="WARNING", code="W", message="m"),
            ProductMatchCandidate(
                processing_job_id=job.id,
                left_entity_type="PRODUCT",
                left_entity_id=uuid4(),
                right_entity_type="PRODUCT",
                right_entity_id=uuid4(),
                status="OPEN",
            ),
            FieldReviewItem(processing_job_id=job.id, target_field="w", status="PENDING", candidate_value="12 кг"),
            UserClarification(
                question_id="qq", processing_job_id=job.id, scope_type="P", question_text="?", status="OPEN"
            ),
            AIUsageRecord(
                processing_job_id=job.id,
                provider="p",
                model_id="m",
                operation="o",
                actual_amount=Decimal("0.6"),
                input_tokens=100,
                output_tokens=50,
            ),
            AIUsageRecord(processing_job_id=job.id, provider="p", model_id="m", operation="o2"),
        ]
    )
    session.commit()


def test_compute_quality_metrics_full_job(
    session: Session, job: ProcessingJob, make_card: Callable[..., ProductCard]
) -> None:
    _seed_pipeline(session, job)
    first, second = make_card(), make_card({"title": "Нечто"})
    cv.decide_card(session, first.card_id, decision=ApprovalStatus.APPROVED, version=1, fingerprint=first.fingerprint)
    cv.decide_card(session, second.card_id, decision=ApprovalStatus.APPROVED, version=1, fingerprint=second.fingerprint)
    cv.edit_card(session, second.card_id, field_edits={"title": "Стол v2"})  # подтверждение устарело
    session.commit()
    metrics = compute_quality_metrics(session, job.id)
    coverage = metrics["coverage"]
    assert (coverage["pages_total"], coverage["pages_completed"], coverage["pages_failed"]) == (4, 2, 1)
    assert coverage["pages_coverage"] == "0.5000" and coverage["blocks_total"] == 1
    assert coverage["evidence_confirmed_ratio"] == "0.3333" and coverage["prices_scope_ratio"] == "0.5000"
    assert coverage["cards_complete"] == 1 and coverage["cards_complete_ratio"] == "0.5000"
    conflicts = metrics["conflicts"]
    assert conflicts == {
        "open_match_candidates": 1,
        "rejected_evidence": 1,
        "unconfirmed_price_scope": 1,
        "open_field_reviews": 1,
        "open_clarifications": 1,
    }
    assert metrics["cards"] == {"total": 2, "approved": 1, "pending": 1, "rejected": 0, "stale_approvals": 0}
    assert metrics["issues"] == {"total": 2, "errors": 1, "warnings": 1}
    ai = metrics["ai"]
    assert ai["cost"]["unknown_calls"] == 1 and ai["cost"]["unknown"] is True
    assert ai["input_tokens"] == 100 and ai["cost"]["actual"] == "0.600000"
    assert ai["cost_per_approved_card"]["value"] == "0.600000"
    assert ai["cost_per_approved_card"]["basis"] == "incomplete_unknown_costs"


def test_stale_approvals_are_not_counted_as_approved(session: Session, make_card: Callable[..., ProductCard]) -> None:
    card = make_card()
    card.approval_status = "APPROVED"  # без review и без совпадения fingerprint
    session.commit()
    assert approved_cards_count(session, card.processing_job_id) == 0
    metrics = compute_quality_metrics(session, card.processing_job_id)
    assert metrics["cards"]["stale_approvals"] == 1


def test_build_quality_report_is_idempotent_upsert(session: Session, job: ProcessingJob) -> None:
    session.add(
        AIUsageRecord(
            processing_job_id=job.id, provider="p", model_id="m", operation="o", estimated_amount=Decimal("0.3")
        )
    )
    session.commit()
    report = build_quality_report(session, job.id)
    session.commit()
    assert report.ai_cost_actual is None and report.ai_cost_estimated == Decimal("0.3")
    assert report.ai_cost_unknown is False and report.approved_cards_count == 0
    again = build_quality_report(session, job.id)
    assert again.id == report.id
    assert len(session.execute(select(ProcessingQualityReport)).scalars().all()) == 1


def test_quality_metrics_unknown_job(session: Session) -> None:
    with pytest.raises(AppError) as err:
        compute_quality_metrics(session, uuid4())
    assert err.value.code == "JOB_NOT_FOUND"
