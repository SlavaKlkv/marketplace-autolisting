"""Подтверждение / отклонение версии карточки и проверка актуальности."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import ProductCard, ProductCardReview
from app.schemas.domain import ProductCardReviewContract
from app.schemas.enums import ApprovalStatus
from app.services.card_versioning.errors import business_error, stale_approval_error
from app.services.card_versioning.queries import get_latest_card, to_contract
from app.services.card_versioning.workflow import refresh_job_review_status


def assert_review_matches(card: ProductCard, version: int, fingerprint: str, status: ApprovalStatus) -> None:
    """Проверка по контракту: подтверждение должно относиться к текущей версии и fingerprint."""
    review = ProductCardReviewContract(
        card_id=card.card_id, version=version, fingerprint=fingerprint, approval_status=status
    )
    try:
        review.assert_matches_card(to_contract(card))
    except ValueError as exc:
        raise stale_approval_error() from exc


def decide_card(
    session: Session,
    card_id: UUID,
    *,
    decision: ApprovalStatus,
    version: int,
    fingerprint: str,
    reviewer: str | None = None,
    comment: str | None = None,
    locale: str | None = None,
) -> ProductCard:
    """Подтверждение/отклонение конкретной версии; устаревшая версия или fingerprint блокируются."""
    if decision == ApprovalStatus.PENDING:
        raise business_error("INVALID_DECISION", "Решение должно быть APPROVED или REJECTED.", 422)
    current = get_latest_card(session, card_id)
    assert_review_matches(current, version, fingerprint, decision)
    current.approval_status = decision.value
    if decision == ApprovalStatus.APPROVED and locale:
        updated_payload = dict(current.payload) if isinstance(current.payload, dict) else {}
        updated_payload["approved_locale"] = locale
        current.payload = updated_payload
    review = session.execute(
        select(ProductCardReview).where(
            ProductCardReview.product_card_id == current.id, ProductCardReview.fingerprint == fingerprint
        )
    ).scalar_one_or_none()
    if review is None:
        review = ProductCardReview(
            product_card_id=current.id,
            card_id=current.card_id,
            version=current.version,
            fingerprint=fingerprint,
            approval_status=decision.value,
        )
        session.add(review)
    review.approval_status = decision.value
    review.reviewer_external_id = reviewer
    review.decision_at = datetime.now(UTC)
    review.comment = comment
    session.flush()
    refresh_job_review_status(session, current.processing_job_id)
    return current


def assert_approval_current(session: Session, card_id: UUID) -> ProductCard:
    """Проверка перед экспортом/публикацией: подтверждение должно относиться к актуальной версии."""
    current = get_latest_card(session, card_id)
    review = session.execute(
        select(ProductCardReview).where(
            ProductCardReview.card_id == card_id,
            ProductCardReview.version == current.version,
            ProductCardReview.fingerprint == current.fingerprint,
            ProductCardReview.approval_status == ApprovalStatus.APPROVED.value,
        )
    ).scalar_one_or_none()
    if current.approval_status != ApprovalStatus.APPROVED.value or review is None:
        raise stale_approval_error()
    return current
