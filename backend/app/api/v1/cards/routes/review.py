"""Маршруты согласования и решений по кандидатам обогащения."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.agents.card_content import CardContentAgent
from app.api.v1.cards import mappers
from app.api.v1.cards.schemas import (
    AcceptSuitableRequest,
    AcceptSuitableResponse,
    BulkReviewRequest,
    BulkReviewResult,
    CardSummary,
    EditResponse,
    FieldDecisionRequest,
    ReviewRequest,
)
from app.api.v1.stage5_deps import get_card_agent
from app.deps import get_sync_session
from app.errors import AppError
from app.schemas.enums import ApprovalStatus
from app.services import card_versioning as versioning

router = APIRouter(prefix="/cards", tags=["cards · review"])


@router.post("/review/bulk", response_model=list[BulkReviewResult])
def bulk_review(body: BulkReviewRequest, session: Session = Depends(get_sync_session)) -> list[BulkReviewResult]:
    """Массовое согласование: устаревшие карточки не подтверждаются и возвращаются с кодом ошибки."""
    results: list[BulkReviewResult] = []
    for item in body.items:
        try:
            card = versioning.decide_card(
                session,
                item.card_id,
                decision=ApprovalStatus(body.decision),
                version=item.version,
                fingerprint=item.fingerprint,
                reviewer=body.reviewer,
                locale=body.locale,
            )
            results.append(BulkReviewResult(card_id=item.card_id, ok=True, version=card.version))
        except AppError as exc:
            results.append(BulkReviewResult(card_id=item.card_id, ok=False, error_code=exc.code))
    session.commit()
    return results


@router.post("/{card_id}/review", response_model=CardSummary)
def review_card(card_id: UUID, body: ReviewRequest, session: Session = Depends(get_sync_session)) -> CardSummary:
    """Подтверждение/отклонение версии: несовпадение версии или fingerprint → 409 `STALE_APPROVAL`."""
    card = versioning.decide_card(
        session,
        card_id,
        decision=ApprovalStatus(body.decision),
        version=body.version,
        fingerprint=body.fingerprint,
        reviewer=body.reviewer,
        comment=body.comment,
        locale=body.locale,
    )
    session.commit()
    return mappers.summary(card)


@router.post("/{card_id}/field-reviews/accept-suitable", response_model=AcceptSuitableResponse)
def accept_suitable(
    card_id: UUID,
    body: AcceptSuitableRequest,
    session: Session = Depends(get_sync_session),
    agent: CardContentAgent = Depends(get_card_agent),
) -> AcceptSuitableResponse:
    """«Принять все подходящие»: подходящие кандидаты применяются одной новой PENDING-версией."""
    before = versioning.get_latest_card(session, card_id).version
    items, card = versioning.accept_suitable_candidates(
        session,
        card_id,
        version=body.version,
        fingerprint=body.fingerprint,
        decided_by=body.decided_by,
        agent=agent,
    )
    session.commit()
    return AcceptSuitableResponse(
        accepted_item_ids=[item.id for item in items],
        created_new_version=card.version != before,
        card=mappers.summary(card),
    )


@router.post("/{card_id}/field-reviews/{item_id}/decision", response_model=EditResponse)
def field_review_decision(
    card_id: UUID,
    item_id: UUID,
    body: FieldDecisionRequest,
    session: Session = Depends(get_sync_session),
    agent: CardContentAgent = Depends(get_card_agent),
) -> EditResponse:
    """Принять/отклонить кандидата; принятие создаёт новую PENDING-версию, отклонение — нет."""
    before = versioning.get_latest_card(session, card_id)
    _item, card = versioning.decide_field_review(
        session,
        item_id,
        decision=body.decision,
        version=body.version,
        fingerprint=body.fingerprint,
        decided_by=body.decided_by,
        comment=body.comment,
        agent=agent,
    )
    session.commit()
    return EditResponse(created_new_version=card.version != before.version, card=mappers.summary(card))
