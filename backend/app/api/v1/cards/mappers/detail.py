"""Маппинг детальной карточки и связанных ответов редактирования."""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from app.agents.card_content.constants import FIELD_ORIGIN_POLICY
from app.agents.card_content.generators import reconcile_generated_text_origins
from app.api.v1.cards.mappers.review import (
    approval_current,
    clarification_out,
    media_for_card,
    readiness,
    review_items,
)
from app.api.v1.cards.mappers.sources import sources_for_card
from app.api.v1.cards.schemas import CardDetail, CardSummary, EditResponse, LocaleOut
from app.models import ProductCard
from app.schemas.enums import ClarificationStatus
from app.services import card_versioning as versioning
from app.services.clarification import clarifications_relevant_to_card, list_clarifications
from app.services.content_profile import ContentProfileContract
from app.services.localization import ORIGINAL_LABELS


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


def _ensure_evidence_linked(session: Session, card: ProductCard) -> None:
    """Досвязывает evidence задачи к товарам для legacy-карточек перед показом источников.

    Старые карточки (до появления привязки) не имеют `linked_entity_id`, из-за чего
    источники пропадали. Повторная досвязка идемпотентна и ограничена одной задачей.
    """
    if card.product_id is None and card.variant_id is None:
        return
    from app.services.job_pipeline.card_source_linking import link_evidence_for_card

    try:
        link_evidence_for_card(session, card)
    except Exception:  # noqa: BLE001 - досвязка не должна ломать чтение карточки
        return


def detail(
    session: Session,
    card: ProductCard,
    profile: ContentProfileContract,
    *,
    locale: str | None = None,
    translator: Any | None = None,
) -> CardDetail:
    _ensure_evidence_linked(session, card)
    media = media_for_card(session, card)
    sources_list = sources_for_card(session, card)
    job_clarifications = list_clarifications(session, card.processing_job_id)
    card_clarifications = clarifications_relevant_to_card(
        job_clarifications,
        card_id=card.card_id,
        product_id=card.product_id,
    )
    # В карточке только открытые вопросы: ANSWERED/RESOLVED после ответа сразу скрываем.
    open_items = [
        clarification_out(item, locale=locale, translator=translator)
        for item in card_clarifications
        if item.status == ClarificationStatus.OPEN.value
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
        sources=sources_list,
        clarifications=open_items,
        readiness=readiness(
            session,
            card,
            profile,
            media,
            clarifications=job_clarifications,
            approval_current_value=is_approval_current,
            locale=locale,
        ),
        approval_current=is_approval_current,
    )


def edit_response(result: versioning.VersionResult) -> EditResponse:
    return EditResponse(created_new_version=result.created, card=summary(result.card))
