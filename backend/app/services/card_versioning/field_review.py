"""Решения по кандидатам полей и массовое принятие подходящих."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.card_content import CardContentAgent
from app.domain.fact_guard import apply_confirmed_fact
from app.models import FieldEvidence, FieldReviewDecision, FieldReviewItem, ProductCard
from app.schemas.enums import AssociationStatus, EvidenceSourceType, FactConfirmationSource
from app.services.card_versioning.errors import business_error
from app.services.card_versioning.queries import assert_expected, get_latest_card
from app.services.card_versioning.regeneration import update_facts_for_card


def field_item(session: Session, item_id: UUID) -> FieldReviewItem:
    item = session.get(FieldReviewItem, item_id)
    if item is None:
        raise business_error("FIELD_REVIEW_NOT_FOUND", "Элемент проверки поля не найден.", 404)
    return item


def card_for_item(session: Session, item: FieldReviewItem) -> ProductCard:
    if item.product_card_id is None:
        raise business_error("FIELD_REVIEW_NO_CARD", "Элемент проверки не привязан к карточке.", 422)
    anchor = session.get(ProductCard, item.product_card_id)
    if anchor is None:
        raise business_error("CARD_NOT_FOUND", "Карточка не найдена.", 404)
    return get_latest_card(session, anchor.card_id)


def record_decision(
    session: Session,
    item: FieldReviewItem,
    card: ProductCard,
    decision: str,
    decided_by: str | None,
    comment: str | None,
) -> None:
    session.add(
        FieldReviewDecision(
            field_review_item_id=item.id,
            product_card_id=card.id,
            card_id=card.card_id,
            version=card.version,
            fingerprint=card.fingerprint,
            decision=decision,
            decided_by=decided_by,
            evidence_ids=[str(item.evidence_id)] if item.evidence_id else [],
            comment=comment,
        )
    )
    item.status = "ACCEPTED" if decision == "ACCEPT" else "REJECTED"


def set_evidence_status(session: Session, item: FieldReviewItem, status: AssociationStatus) -> FieldEvidence | None:
    if item.evidence_id is None:
        return None
    evidence = session.get(FieldEvidence, item.evidence_id)
    if evidence is not None:
        evidence.association_status = status.value
    return evidence


def accept_patch(
    items: list[FieldReviewItem], evidences: dict[UUID, FieldEvidence | None], facts: dict[str, Any]
) -> tuple[dict[str, Any], dict[str, str]]:
    """Значения кандидатов проходят через `fact_guard`: запись только при подтверждении пользователем."""
    patch: dict[str, Any] = {}
    origins: dict[str, str] = {}
    working = dict(facts)
    for item in items:
        evidence = evidences.get(item.id)
        source = EvidenceSourceType(evidence.source_type) if evidence is not None else EvidenceSourceType.EXTERNAL_WEB
        working = apply_confirmed_fact(
            working,
            item.target_field,
            item.candidate_value,
            source_type=source,
            association_status=AssociationStatus.CONFIRMED,
            confirmation_source=FactConfirmationSource.USER_CONFIRMED,
        )
        patch[item.target_field] = item.candidate_value
        origins[item.target_field] = source.value
    return patch, origins


def decide_field_review(
    session: Session,
    item_id: UUID,
    *,
    decision: str,
    version: int,
    fingerprint: str,
    decided_by: str | None = None,
    comment: str | None = None,
    agent: CardContentAgent | None = None,
) -> tuple[FieldReviewItem, ProductCard]:
    """Решение по кандидату поля; ACCEPT меняет факты и порождает новую PENDING-версию карточки."""
    if decision not in {"ACCEPT", "REJECT"}:
        raise business_error("INVALID_DECISION", "Решение должно быть ACCEPT или REJECT.", 422)
    item = field_item(session, item_id)
    card = card_for_item(session, item)
    assert_expected(card, version, fingerprint)
    if item.status != "PENDING":
        raise business_error("FIELD_REVIEW_ALREADY_DECIDED", "Решение по элементу уже принято.")
    if decision == "ACCEPT" and not (item.candidate_value and str(item.candidate_value).strip()):
        raise business_error(
            "FIELD_REVIEW_NO_CANDIDATE",
            "Нельзя принять предложение без значения кандидата.",
            422,
        )
    record_decision(session, item, card, decision, decided_by, comment)
    if decision == "REJECT":
        set_evidence_status(session, item, AssociationStatus.REJECTED)
        session.flush()
        return item, card
    evidence = set_evidence_status(session, item, AssociationStatus.CONFIRMED)
    patch, origins = accept_patch([item], {item.id: evidence}, dict(card.payload.get("facts") or {}))
    result = update_facts_for_card(
        session,
        card,
        patch,
        fact_origins=origins,
        agent=agent,
        actor=decided_by,
        change_source="FIELD_REVIEW_ACCEPT",
    )
    return item, result.card


def is_suitable_candidate(item: FieldReviewItem, facts: dict[str, Any]) -> bool:
    """«Подходящий» кандидат: ожидает решения, имеет значение и не конфликтует с уже подтверждённым фактом."""
    if item.status != "PENDING" or not item.candidate_value or not item.candidate_value.strip():
        return False
    existing = facts.get(item.target_field)
    return existing is None or str(existing).strip() == item.candidate_value.strip()


def accept_suitable_candidates(
    session: Session,
    card_id: UUID,
    *,
    version: int,
    fingerprint: str,
    decided_by: str | None = None,
    agent: CardContentAgent | None = None,
) -> tuple[list[FieldReviewItem], ProductCard]:
    """«Принять все подходящие»: все подходящие кандидаты применяются одной новой PENDING-версией."""
    card = get_latest_card(session, card_id)
    assert_expected(card, version, fingerprint)
    facts = dict(card.payload.get("facts") or {})
    anchors = select(ProductCard.id).where(ProductCard.card_id == card_id)
    items = [
        item
        for item in session.execute(
            select(FieldReviewItem)
            .where(FieldReviewItem.product_card_id.in_(anchors))
            .order_by(FieldReviewItem.created_at)
        ).scalars()
        if is_suitable_candidate(item, facts)
    ]
    # Два кандидата на одно поле — конфликт: решает человек, массовое принятие их пропускает
    counts: dict[str, int] = {}
    for item in items:
        counts[item.target_field] = counts.get(item.target_field, 0) + 1
    items = [item for item in items if counts[item.target_field] == 1]
    if not items:
        return [], card
    evidences = {item.id: set_evidence_status(session, item, AssociationStatus.CONFIRMED) for item in items}
    for item in items:
        record_decision(session, item, card, "ACCEPT", decided_by, "accept_suitable")
    patch, origins = accept_patch(items, evidences, facts)
    result = update_facts_for_card(
        session,
        card,
        patch,
        fact_origins=origins,
        agent=agent,
        actor=decided_by,
        change_source="FIELD_REVIEW_ACCEPT_SUITABLE",
    )
    return items, result.card
