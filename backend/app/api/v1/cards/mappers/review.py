"""Маппинг уточнений, согласования и элементов review."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.cards.schemas import ClarificationOut, FieldReviewItemOut, MediaOut
from app.errors import AppError
from app.models import FieldEvidence, FieldReviewItem, ProductCard, ProductMedia, UserClarification
from app.schemas.enums import ClarificationStatus
from app.services import card_versioning as versioning
from app.services.clarification import list_clarifications
from app.services.content_profile import ContentProfileContract
from app.services.job_pipeline.matching_media import choose_primary_media_id
from app.services.job_pipeline.media_gallery import gallery_visible_media
from app.services.localization import system_messages
from app.services.readiness import ReadinessReport, compute_readiness


def media_for_card(session: Session, card: ProductCard) -> list[MediaOut]:
    """Media для галереи: без служебных quarantine/SOURCE_DOCUMENT рядом с кропами."""
    if card.product_id is None:
        return []
    rows = list(
        session.execute(
            select(ProductMedia).where(ProductMedia.product_id == card.product_id).order_by(ProductMedia.created_at)
        ).scalars()
    )
    visible = gallery_visible_media(rows)
    media = card.payload.get("media") or {}
    excluded = set(media.get("excluded") or [])
    primary = media.get("primary")
    visible_ids = {str(row.id) for row in visible}
    # Primary мог указывать на скрытый архив — переназначаем среди видимых кадров.
    if primary is not None and str(primary) not in visible_ids and visible:
        primary = str(choose_primary_media_id(visible) or visible[0].id)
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
        for row in visible
    ]


def clarification_out(
    item: UserClarification,
    *,
    locale: str | None = None,
    translator: Any | None = None,
) -> ClarificationOut:
    question_text = system_messages.localize_clarification_question(
        item.reason,
        item.question_text,
        locale,
        params=item.question_params,
        translator=translator,
    )
    options = system_messages.localize_clarification_options(list(item.answer_options), locale, translator=translator)
    return ClarificationOut(
        id=item.id,
        question_id=item.question_id,
        question_version=item.question_version,
        scope_type=item.scope_type,
        target_field=item.target_field,
        reason=item.reason,
        question_text=question_text,
        question_params=dict(item.question_params or {}),
        is_blocking=item.is_blocking,
        answer_options=options,
        answer_text=item.answer_text,
        status=item.status,
    )


def approval_current(session: Session, card: ProductCard) -> bool:
    try:
        versioning.assert_approval_current(session, card.card_id)
    except AppError:
        return False
    return True


def _has_actionable_candidate(item: FieldReviewItem) -> bool:
    """True, если у review-item есть непустое значение для Принять/Отклонить."""
    return bool(item.candidate_value and str(item.candidate_value).strip())


def review_items(session: Session, card: ProductCard) -> list[FieldReviewItemOut]:
    """Возвращает только actionable review-items (без пустых «missing field» заглушек)."""
    anchors = select(ProductCard.id).where(ProductCard.card_id == card.card_id)
    items = [
        item
        for item in session.execute(
            select(FieldReviewItem)
            .where(FieldReviewItem.product_card_id.in_(anchors))
            .order_by(FieldReviewItem.created_at)
        ).scalars()
        if _has_actionable_candidate(item)
    ]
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
    locale: str | None = None,
) -> ReadinessReport:
    job_clarifications = (
        list_clarifications(session, card.processing_job_id) if clarifications is None else clarifications
    )
    blocking = [
        item for item in job_clarifications if item.is_blocking and item.status != ClarificationStatus.RESOLVED.value
    ]
    approved_value = approval_current(session, card) if approval_current_value is None else approval_current_value
    report = compute_readiness(
        payload=card.payload,
        category_code=card.category_code,
        locales=[versioning.locale_to_dict(row) for row in versioning.list_locales(session, card)],
        media_count=len(media),
        open_blocking_clarifications=len(blocking),
        approval_current=approved_value,
        profile=profile,
    )
    return system_messages.localize_readiness_report(report, locale)
