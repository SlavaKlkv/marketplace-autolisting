"""Преобразование доменных моделей карточек в ответы API."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.card_content.constants import FIELD_ORIGIN_POLICY
from app.agents.card_content.generators import reconcile_generated_text_origins
from app.api.v1.cards.schemas import (
    CardDetail,
    CardSummary,
    ClarificationOut,
    EditResponse,
    FieldReviewItemOut,
    LocaleOut,
    MediaOut,
)
from app.errors import AppError
from app.models import FieldEvidence, FieldReviewItem, ProductCard, ProductMedia, UserClarification
from app.schemas.enums import ClarificationStatus
from app.services import card_versioning as versioning
from app.services.clarification import list_clarifications
from app.services.content_profile import ContentProfileContract
from app.services.localization import ORIGINAL_LABELS
from app.services.readiness import ReadinessReport, compute_readiness


def summary(card: ProductCard) -> CardSummary:
    fields = (card.payload.get("fields") or {}) if isinstance(card.payload, dict) else {}
    return CardSummary(
        card_id=card.card_id,
        version=card.version,
        fingerprint=card.fingerprint,
        approval_status=card.approval_status,
        processing_job_id=card.processing_job_id,
        category_code=card.category_code,
        category_path=card.category_path,
        title=fields.get("title"),
        price=card.payload.get("price"),
    )


def locale_out(item: dict[str, Any]) -> LocaleOut:
    extra = dict(item.get("fields") or {})
    return LocaleOut(
        locale=item["locale"],
        title=item.get("title"),
        description=item.get("description"),
        original_title=item.get("original_title"),
        original_description=item.get("original_description"),
        original_language=item.get("original_language"),
        is_original=bool(item.get("is_original")),
        origin_label=str(extra.get("origin_label") or ORIGINAL_LABELS["ru"]),
        fields=extra,
    )


def media_for_card(session: Session, card: ProductCard) -> list[MediaOut]:
    if card.product_id is None:
        return []
    rows = session.execute(
        select(ProductMedia).where(ProductMedia.product_id == card.product_id).order_by(ProductMedia.created_at)
    ).scalars()
    media = card.payload.get("media") or {}
    excluded = set(media.get("excluded") or [])
    primary = media.get("primary")
    return [
        MediaOut(
            id=row.id,
            storage_key=row.storage_key,
            mime_type=row.mime_type,
            width=row.width,
            height=row.height,
            is_exact_duplicate=row.is_exact_duplicate,
            is_primary=str(row.id) == str(primary),
            is_excluded=str(row.id) in excluded,
            content_url=f"/api/v1/cards/{card.card_id}/media/{row.id}/content",
        )
        for row in rows
    ]


def clarification_out(item: UserClarification) -> ClarificationOut:
    return ClarificationOut(
        id=item.id,
        question_id=item.question_id,
        question_version=item.question_version,
        scope_type=item.scope_type,
        target_field=item.target_field,
        reason=item.reason,
        question_text=item.question_text,
        is_blocking=item.is_blocking,
        answer_options=list(item.answer_options),
        answer_text=item.answer_text,
        status=item.status,
    )


def approval_current(session: Session, card: ProductCard) -> bool:
    try:
        versioning.assert_approval_current(session, card.card_id)
    except AppError:
        return False
    return True


def review_items(session: Session, card: ProductCard) -> list[FieldReviewItemOut]:
    anchors = select(ProductCard.id).where(ProductCard.card_id == card.card_id)
    items = list(
        session.execute(
            select(FieldReviewItem)
            .where(FieldReviewItem.product_card_id.in_(anchors))
            .order_by(FieldReviewItem.created_at)
        ).scalars()
    )
    evidence_ids = [item.evidence_id for item in items if item.evidence_id is not None]
    evidence_by_id: dict[UUID, FieldEvidence] = {}
    if evidence_ids:
        for row in session.execute(select(FieldEvidence).where(FieldEvidence.id.in_(evidence_ids))).scalars():
            evidence_by_id[row.id] = row
    out: list[FieldReviewItemOut] = []
    for item in items:
        linked = evidence_by_id.get(item.evidence_id) if item.evidence_id is not None else None
        out.append(
            FieldReviewItemOut(
                id=item.id,
                target_field=item.target_field,
                status=item.status,
                reason=item.reason,
                candidate_value=item.candidate_value,
                evidence_id=item.evidence_id,
                source_type=linked.source_type if linked else None,
                publisher_domain=linked.publisher_domain if linked else None,
                canonical_url=linked.canonical_url if linked else None,
            )
        )
    return out


def readiness(
    session: Session,
    card: ProductCard,
    profile: ContentProfileContract,
    media: list[MediaOut],
    *,
    clarifications: list[UserClarification] | None = None,
    approval_current_value: bool | None = None,
) -> ReadinessReport:
    job_clarifications = (
        list_clarifications(session, card.processing_job_id) if clarifications is None else clarifications
    )
    blocking = [
        item for item in job_clarifications if item.is_blocking and item.status != ClarificationStatus.RESOLVED.value
    ]
    approved_value = approval_current(session, card) if approval_current_value is None else approval_current_value
    return compute_readiness(
        payload=card.payload,
        category_code=card.category_code,
        locales=[versioning.locale_to_dict(row) for row in versioning.list_locales(session, card)],
        media_count=len(media),
        open_blocking_clarifications=len(blocking),
        approval_current=approved_value,
        profile=profile,
    )


def presented_card_payload(card: ProductCard, profile: ContentProfileContract) -> tuple[dict[str, Any], dict[str, str]]:
    """Отдаёт payload и происхождения полей; старые карточки без политики приводит к шаблону."""
    raw = card.payload if isinstance(card.payload, dict) else {}
    payload = dict(raw)
    raw_generation = payload.get("generation")
    generation: dict[str, Any] = raw_generation if isinstance(raw_generation, dict) else {}
    origins = dict(payload.get("field_origins") or {})
    if generation.get("field_origin_policy") == FIELD_ORIGIN_POLICY:
        return payload, origins
    raw_fields = payload.get("fields")
    raw_facts = payload.get("facts")
    fields: dict[str, Any] = raw_fields if isinstance(raw_fields, dict) else {}
    facts: dict[str, Any] = raw_facts if isinstance(raw_facts, dict) else {}
    locale_raw = generation.get("locale")
    locale = locale_raw if isinstance(locale_raw, str) and locale_raw else "ru"
    origins = reconcile_generated_text_origins(
        origins,
        fields=fields,
        facts=facts,
        profile=profile,
        locale=locale,
    )
    payload["field_origins"] = origins
    return payload, origins


def detail(session: Session, card: ProductCard, profile: ContentProfileContract) -> CardDetail:
    media = media_for_card(session, card)
    job_clarifications = list_clarifications(session, card.processing_job_id)
    open_items = [
        clarification_out(item) for item in job_clarifications if item.status != ClarificationStatus.RESOLVED.value
    ]
    is_approval_current = approval_current(session, card)
    payload, field_origins = presented_card_payload(card, profile)
    return CardDetail(
        **summary(card).model_dump(),
        payload=payload,
        field_origins=field_origins,
        locales=[locale_out(versioning.locale_to_dict(row)) for row in versioning.list_locales(session, card)],
        review_items=review_items(session, card),
        media=media,
        clarifications=open_items,
        readiness=readiness(
            session,
            card,
            profile,
            media,
            clarifications=job_clarifications,
            approval_current_value=is_approval_current,
        ),
        approval_current=is_approval_current,
    )


def edit_response(result: versioning.VersionResult) -> EditResponse:
    return EditResponse(created_new_version=result.created, card=summary(result.card))
