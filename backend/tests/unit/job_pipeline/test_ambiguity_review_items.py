"""Тесты: FieldReviewItem только для actionable-кандидатов."""

from __future__ import annotations

from collections.abc import Callable
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import FieldReviewItem, ProcessingJob, ProductCard, SourceDocument
from app.services.job_pipeline.cards import (
    _actionable_ambiguity_candidate,
    _create_ambiguity_review_items,
)


def test_actionable_ambiguity_candidate_requires_value_or_options() -> None:
    assert _actionable_ambiguity_candidate({"default_choice": "Acme"}) == "Acme"
    assert _actionable_ambiguity_candidate({"options": ["A", "B"]}) == "A"
    assert _actionable_ambiguity_candidate({"default_choice": "  ", "options": []}) is None
    assert (
        _actionable_ambiguity_candidate(
            {
                "field": "price",
                "question": "Отсутствует обязательное поле 'price'",
                "default_choice": None,
                "options": [],
            }
        )
        is None
    )


def test_create_ambiguity_review_items_skips_empty_missing_fields(
    session: Session,
    make_job_and_doc: Callable[..., tuple[ProcessingJob, SourceDocument]],
) -> None:
    job, _document = make_job_and_doc("photo.jpg", sha_char="a", size_bytes=32)
    card = ProductCard(
        card_id=uuid4(),
        processing_job_id=job.id,
        version=1,
        fingerprint="fp-empty-review",
        approval_status="PENDING",
        is_latest=True,
        category_code="DEFAULT",
        payload={"facts": {"title": "Headphones"}},
    )
    session.add(card)
    session.flush()

    created = _create_ambiguity_review_items(
        session,
        job_id=job.id,
        card=card,
        ambiguities=[
            {
                "category": "price_unit_or_scope",
                "field": "price",
                "question": "Отсутствует обязательное поле 'price' (шаблон DEFAULT)",
                "severity": "blocking",
                "options": [],
                "default_choice": None,
            },
            {
                "category": "term_ambiguity",
                "field": "color",
                "question": "Какой цвет основной?",
                "severity": "advisory",
                "options": ["серебристый", "чёрный"],
                "default_choice": "серебристый",
            },
        ],
        seen_keys=set(),
    )
    session.flush()

    assert created == 1
    items = list(session.execute(select(FieldReviewItem).where(FieldReviewItem.processing_job_id == job.id)).scalars())
    assert len(items) == 1
    assert items[0].target_field == "color"
    assert items[0].candidate_value == "серебристый"
