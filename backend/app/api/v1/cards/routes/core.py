"""Основные маршруты просмотра и редактирования карточек."""

from __future__ import annotations

from typing import Annotated, Any, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Header, Query, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.card_content import GENERATED_TEXT_FIELDS, CardContentAgent
from app.api.v1.cards import mappers
from app.api.v1.cards.schemas import (
    CardDetail,
    CardSummary,
    CardVersionOut,
    ClarificationOut,
    EditCardRequest,
    EditLocaleRequest,
    EditResponse,
    LocaleOut,
    MediaOut,
    RegenerateRequest,
    RestoreVersionRequest,
    UserRequestBody,
)
from app.api.v1.stage5_deps import get_card_agent, get_content_profile, get_request_locale, get_text_translator
from app.deps import get_sync_session
from app.errors import AppError, ErrorCategory
from app.models import ProductCard, ProductCardChange
from app.schemas.enums import ApprovalStatus
from app.services import card_versioning as versioning
from app.services.clarification import answer_clarification, create_clarification, resolve_clarification
from app.services.content_profile import ContentProfileContract
from app.services.occ_guard import ObservedCardGuard, compute_card_etag, parse_if_match
from app.services.outbox import enqueue_outbox_event
from app.services.readiness import ReadinessReport

router = APIRouter(prefix="/cards", tags=["cards"])


@router.get("", response_model=list[CardSummary])
def list_cards(
    job_id: UUID | None = None,
    approval_status: ApprovalStatus | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    session: Session = Depends(get_sync_session),
) -> list[CardSummary]:
    """Актуальные версии карточек (по задаче и статусу согласования)."""
    stmt = select(ProductCard).where(ProductCard.is_latest.is_(True))
    if job_id is not None:
        stmt = stmt.where(ProductCard.processing_job_id == job_id)
    if approval_status is not None:
        stmt = stmt.where(ProductCard.approval_status == approval_status.value)
    rows = session.execute(stmt.order_by(ProductCard.created_at, ProductCard.card_id).limit(limit).offset(offset))
    return [mappers.summary(card) for card in rows.scalars()]


@router.get("/{card_id}", response_model=CardDetail)
def get_card(
    card_id: UUID,
    response: Response,
    version: int | None = Query(default=None, ge=1),
    session: Session = Depends(get_sync_session),
    profile: ContentProfileContract = Depends(get_content_profile),
    request_locale: Annotated[str | None, Depends(get_request_locale)] = None,
    translator: Annotated[Any, Depends(get_text_translator)] = None,
) -> CardDetail:
    """Карточка для Side-by-side Review: версия, происхождение полей, локали, кандидаты, медиа, готовность."""
    card = (
        versioning.get_card_version(session, card_id, version)
        if version is not None
        else versioning.get_latest_card(session, card_id)
    )
    fields = card.payload.get("fields") if isinstance(card.payload, dict) else None
    etag = compute_card_etag(str(card.card_id), card.version, fields if isinstance(fields, dict) else None)
    response.headers["ETag"] = f'"{etag}"'
    return mappers.detail(session, card, profile, locale=request_locale, translator=translator)


@router.get("/{card_id}/versions", response_model=list[CardVersionOut])
def card_versions(card_id: UUID, session: Session = Depends(get_sync_session)) -> list[CardVersionOut]:
    """История версий карточки (источник каждой правки)."""
    versioning.get_latest_card(session, card_id)
    rows = session.execute(
        select(ProductCardChange).where(ProductCardChange.card_id == card_id).order_by(ProductCardChange.to_version)
    ).scalars()
    return [
        CardVersionOut(
            from_version=row.from_version,
            to_version=row.to_version,
            change_source=row.change_source,
            from_fingerprint=row.from_fingerprint,
            to_fingerprint=row.to_fingerprint,
            created_at=row.created_at,
        )
        for row in rows
    ]


@router.post("/{card_id}/versions/{source_version}/restore", response_model=EditResponse)
def restore_card_version_route(
    card_id: UUID,
    source_version: int,
    body: RestoreVersionRequest,
    session: Session = Depends(get_sync_session),
) -> EditResponse:
    """Подставляет в актуальную карточку всю историческую версию или выбранные поля."""
    result = versioning.restore_card_version(
        session,
        card_id,
        source_version=source_version,
        expected_version=body.expected_version,
        expected_fingerprint=body.expected_fingerprint,
        fields=body.fields,
        locale=body.locale,
        actor=body.actor,
    )
    session.commit()
    return EditResponse(created_new_version=result.created, card=mappers.summary(result.card))


@router.get("/{card_id}/locales", response_model=list[LocaleOut])
def card_locales(card_id: UUID, session: Session = Depends(get_sync_session)) -> list[LocaleOut]:
    """Локали актуальной версии (ru/en/zh-CN) с оригиналом и меткой «Оригинал»."""
    card = versioning.get_latest_card(session, card_id)
    return [mappers.locale_out(versioning.locale_to_dict(row)) for row in versioning.list_locales(session, card)]


@router.post("/{card_id}/locales/{locale}", response_model=CardDetail)
def ensure_card_locale(
    card_id: UUID,
    locale: str,
    session: Session = Depends(get_sync_session),
    profile: ContentProfileContract = Depends(get_content_profile),
    agent: CardContentAgent = Depends(get_card_agent),
    request_locale: Annotated[str | None, Depends(get_request_locale)] = None,
    translator: Annotated[Any, Depends(get_text_translator)] = None,
) -> CardDetail:
    """Лениво создаёт и кеширует запрошенную локаль карточки, если её ещё нет."""
    card = versioning.ensure_card_locale(session, card_id, locale, profile=profile, agent=agent)
    session.commit()
    return mappers.detail(session, card, profile, locale=request_locale, translator=translator)


@router.get("/{card_id}/media", response_model=list[MediaOut])
def card_media(card_id: UUID, session: Session = Depends(get_sync_session)) -> list[MediaOut]:
    """Медиа товара карточки с признаками основного и исключённого."""
    return mappers.media_for_card(session, versioning.get_latest_card(session, card_id))


@router.get("/{card_id}/readiness", response_model=ReadinessReport)
def card_readiness(
    card_id: UUID,
    session: Session = Depends(get_sync_session),
    profile: ContentProfileContract = Depends(get_content_profile),
    request_locale: Annotated[str | None, Depends(get_request_locale)] = None,
) -> ReadinessReport:
    """Предварительная Marketplace Listing Readiness."""
    card = versioning.get_latest_card(session, card_id)
    return mappers.readiness(session, card, profile, mappers.media_for_card(session, card), locale=request_locale)


@router.patch("/{card_id}", response_model=EditResponse)
def edit_card(
    card_id: UUID,
    body: EditCardRequest,
    response: Response,
    session: Session = Depends(get_sync_session),
    if_match: str | None = Header(default=None, alias="If-Match"),
) -> EditResponse:
    """Правка полей/локалей/цены/категории/медиа → новая версия `PENDING`; устаревший `expected_*`/`If-Match` → 409."""
    parsed_etag = parse_if_match(if_match)
    if parsed_etag is not None:
        current = versioning.get_latest_card(session, card_id)
        current_fields = current.payload.get("fields") if isinstance(current.payload, dict) else None
        ObservedCardGuard(expected_versions={str(card_id): parsed_etag}).validate(
            str(card_id),
            current.version,
            current_fields if isinstance(current_fields, dict) else None,
        )
    locale_edits: dict[str, dict[str, Any]] | None = None
    if body.locale_edits:
        parsed: dict[str, dict[str, Any]] = {}
        for loc, patch in body.locale_edits.items():
            fields_patch = patch.model_dump(exclude_none=True)
            if fields_patch:
                parsed[loc] = fields_patch
        locale_edits = parsed or None
    result = versioning.edit_card(
        session,
        card_id,
        field_edits=body.fields,
        locale_edits=locale_edits,
        price=body.price,
        clear_price=body.clear_price,
        category=body.category,
        media=body.media,
        expected_version=body.expected_version,
        expected_fingerprint=body.expected_fingerprint,
        actor=body.actor,
    )
    session.commit()
    updated_fields = result.card.payload.get("fields") if isinstance(result.card.payload, dict) else None
    new_etag = compute_card_etag(
        str(result.card.card_id),
        result.card.version,
        updated_fields if isinstance(updated_fields, dict) else None,
    )
    response.headers["ETag"] = f'"{new_etag}"'
    return mappers.edit_response(result)


@router.put("/{card_id}/locales/{locale}", response_model=EditResponse)
def edit_locale(
    card_id: UUID,
    locale: Literal["ru", "en", "zh-CN"],
    body: EditLocaleRequest,
    session: Session = Depends(get_sync_session),
) -> EditResponse:
    """Правка текста локали → новая версия `PENDING`."""
    edits = {
        key: value for key, value in (("title", body.title), ("description", body.description)) if value is not None
    }
    result = versioning.edit_card(
        session,
        card_id,
        locale_edits={locale: edits},
        expected_version=body.expected_version,
        expected_fingerprint=body.expected_fingerprint,
        actor=body.actor,
        change_source="USER_LOCALE_EDIT",
    )
    session.commit()
    return mappers.edit_response(result)


@router.post("/{card_id}/regenerate", response_model=EditResponse)
def regenerate_card(
    card_id: UUID,
    body: RegenerateRequest,
    session: Session = Depends(get_sync_session),
    agent: CardContentAgent = Depends(get_card_agent),
) -> EditResponse:
    """Адресная перегенерация полей из подтверждённых фактов → новая PENDING-версия."""
    unknown = [name for name in body.fields if name not in GENERATED_TEXT_FIELDS]
    if unknown:
        raise AppError(
            code="UNKNOWN_FIELD",
            message=f"Поля нельзя перегенерировать: {', '.join(unknown)}",
            category=ErrorCategory.BUSINESS_VALIDATION,
            http_status=422,
            retryable=False,
        )
    result = versioning.regenerate_fields(
        session,
        card_id,
        body.fields,
        agent=agent,
        locale=body.locale,
        expected_version=body.expected_version,
        expected_fingerprint=body.expected_fingerprint,
        actor=body.actor,
    )
    session.commit()
    return mappers.edit_response(result)


@router.post("/{card_id}/requests", response_model=ClarificationOut)
def user_request(
    card_id: UUID,
    body: UserRequestBody,
    session: Session = Depends(get_sync_session),
    agent: CardContentAgent = Depends(get_card_agent),
    request_locale: Annotated[str | None, Depends(get_request_locale)] = None,
    translator: Annotated[Any, Depends(get_text_translator)] = None,
) -> ClarificationOut:
    """Свободный текстовый запрос: фиксируется, ставится в outbox и сразу применяется к карточке."""
    card = versioning.get_latest_card(session, card_id)
    question_id = f"user-request:{card_id}:{uuid4().hex[:12]}"
    create_clarification(
        session,
        processing_job_id=card.processing_job_id,
        question_id=question_id,
        scope_type="CARD",
        scope_entity_ids=[str(card_id)],
        reason=f"USER_REQUEST:{body.target_field or ''}",
        question_text="Запрос пользователя",
        question_params={},
        is_blocking=False,
    )
    answer_clarification(session, question_id, answer_text=body.text)
    item = resolve_clarification(session, question_id)
    versioning.apply_user_request(
        session,
        card_id,
        body.text,
        target_field=body.target_field,
        agent=agent,
    )
    enqueue_outbox_event(
        session,
        event_type="card.user_request",
        idempotency_key=f"card-user-request:{question_id}",
        payload={"card_id": str(card_id), "question_id": question_id, "text": body.text},
        processing_job_id=card.processing_job_id,
    )
    session.commit()
    return mappers.clarification_out(item, locale=request_locale, translator=translator)
