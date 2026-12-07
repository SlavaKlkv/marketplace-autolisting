"""Маршруты просмотра, редактирования и версионного согласования товарных карточек (Этап 5)."""

from __future__ import annotations

from typing import Any, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.card_content import GENERATED_TEXT_FIELDS, CardContentAgent
from app.api.v1.stage5_deps import get_card_agent, get_content_profile, get_exchange_rate_provider
from app.deps import get_sync_session
from app.errors import AppError, ErrorCategory
from app.models import (
    FieldEvidence,
    FieldReviewItem,
    ProcessingJob,
    ProductCard,
    ProductCardChange,
    ProductMedia,
    UserClarification,
)
from app.providers.contracts import ExchangeRateProvider
from app.providers.fx import SnapshotExchangeRates
from app.schemas.enums import ApprovalStatus, ClarificationStatus
from app.services import card_versioning as versioning
from app.services.clarification import (
    answer_clarification,
    create_clarification,
    list_clarifications,
    resolve_clarification,
)
from app.services.content_profile import ContentProfileContract
from app.services.localization import ORIGINAL_LABELS, required_fx_pairs
from app.services.outbox import enqueue_outbox_event
from app.services.readiness import ReadinessReport, compute_readiness

router = APIRouter(prefix="/cards", tags=["cards"])


# ---------------------------------------------------------------- схемы ответов


class LocaleOut(BaseModel):
    """Локализация карточки с дословным оригиналом и меткой «Оригинал»."""

    locale: str
    title: str | None
    description: str | None
    original_title: str | None
    original_description: str | None
    original_language: str | None
    is_original: bool
    origin_label: str
    fields: dict[str, Any]


class CardSummary(BaseModel):
    """Краткое представление актуальной версии карточки."""

    card_id: UUID
    version: int
    fingerprint: str
    approval_status: str
    processing_job_id: UUID
    category_code: str | None
    category_path: str | None
    title: str | None
    price: dict[str, Any] | None


class FieldReviewItemOut(BaseModel):
    """Кандидат обогащения / элемент проверки поля."""

    id: UUID
    target_field: str
    status: str
    reason: str | None
    candidate_value: str | None
    evidence_id: UUID | None
    source_type: str | None
    publisher_domain: str | None
    canonical_url: str | None


class MediaOut(BaseModel):
    """Медиафайл карточки с признаками основного/исключённого."""

    id: UUID
    storage_key: str
    mime_type: str | None
    width: int | None
    height: int | None
    is_exact_duplicate: bool
    is_primary: bool
    is_excluded: bool


class ClarificationOut(BaseModel):
    """Уточнение пользователю."""

    id: UUID
    question_id: str
    question_version: int
    scope_type: str
    target_field: str | None
    reason: str | None
    question_text: str
    is_blocking: bool
    answer_options: list[Any]
    answer_text: str | None
    status: str


class CardDetail(CardSummary):
    """Полная карточка для Side-by-side Review."""

    payload: dict[str, Any]
    field_origins: dict[str, str]
    locales: list[LocaleOut]
    review_items: list[FieldReviewItemOut]
    media: list[MediaOut]
    clarifications: list[ClarificationOut]
    readiness: ReadinessReport
    approval_current: bool


class CardVersionOut(BaseModel):
    """Запись истории версий."""

    from_version: int | None
    to_version: int
    change_source: str
    from_fingerprint: str | None
    to_fingerprint: str


class EditResponse(BaseModel):
    """Результат изменения: актуальная карточка и признак новой версии."""

    created_new_version: bool
    card: CardSummary


# ---------------------------------------------------------------- преобразования


def _summary(card: ProductCard) -> CardSummary:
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


def _locale_out(item: dict[str, Any]) -> LocaleOut:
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


def _media_for_card(session: Session, card: ProductCard) -> list[MediaOut]:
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
        )
        for row in rows
    ]


def _clarification_out(item: UserClarification) -> ClarificationOut:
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


def _approval_current(session: Session, card: ProductCard) -> bool:
    try:
        versioning.assert_approval_current(session, card.card_id)
    except AppError:
        return False
    return True


def _review_items(session: Session, card: ProductCard) -> list[FieldReviewItemOut]:
    anchors = select(ProductCard.id).where(ProductCard.card_id == card.card_id)
    items = session.execute(
        select(FieldReviewItem).where(FieldReviewItem.product_card_id.in_(anchors)).order_by(FieldReviewItem.created_at)
    ).scalars()
    out: list[FieldReviewItemOut] = []
    for item in items:
        evidence = session.get(FieldEvidence, item.evidence_id) if item.evidence_id else None
        out.append(
            FieldReviewItemOut(
                id=item.id,
                target_field=item.target_field,
                status=item.status,
                reason=item.reason,
                candidate_value=item.candidate_value,
                evidence_id=item.evidence_id,
                source_type=evidence.source_type if evidence else None,
                publisher_domain=evidence.publisher_domain if evidence else None,
                canonical_url=evidence.canonical_url if evidence else None,
            )
        )
    return out


def _readiness(
    session: Session, card: ProductCard, profile: ContentProfileContract, media: list[MediaOut]
) -> ReadinessReport:
    blocking = [
        item
        for item in list_clarifications(session, card.processing_job_id)
        if item.is_blocking and item.status != ClarificationStatus.RESOLVED.value
    ]
    return compute_readiness(
        payload=card.payload,
        category_code=card.category_code,
        locales=[versioning.locale_to_dict(row) for row in versioning.list_locales(session, card)],
        media_count=len(media),
        open_blocking_clarifications=len(blocking),
        approval_current=_approval_current(session, card),
        profile=profile,
    )


def _detail(session: Session, card: ProductCard, profile: ContentProfileContract) -> CardDetail:
    media = _media_for_card(session, card)
    open_items = [
        _clarification_out(item)
        for item in list_clarifications(session, card.processing_job_id)
        if item.status != ClarificationStatus.RESOLVED.value
    ]
    return CardDetail(
        **_summary(card).model_dump(),
        payload=card.payload,
        field_origins=dict(card.payload.get("field_origins") or {}),
        locales=[_locale_out(versioning.locale_to_dict(row)) for row in versioning.list_locales(session, card)],
        review_items=_review_items(session, card),
        media=media,
        clarifications=open_items,
        readiness=_readiness(session, card, profile, media),
        approval_current=_approval_current(session, card),
    )


def _edit_response(result: versioning.VersionResult) -> EditResponse:
    return EditResponse(created_new_version=result.created, card=_summary(result.card))


# ---------------------------------------------------------------- запросы


class VersionGuard(BaseModel):
    """Ссылка на версию, на основе которой принято решение (защита от устаревших данных)."""

    version: int = Field(ge=1)
    fingerprint: str = Field(min_length=8)


class EditCardRequest(BaseModel):
    """Правка карточки: любая правка порождает новую PENDING-версию."""

    expected_version: int | None = Field(default=None, ge=1)
    expected_fingerprint: str | None = None
    fields: dict[str, Any] = Field(default_factory=dict)
    price: dict[str, Any] | None = None
    category: dict[str, str] | None = None
    media: dict[str, Any] | None = None
    actor: str | None = None


class EditLocaleRequest(BaseModel):
    """Правка локализованного текста карточки."""

    expected_version: int | None = Field(default=None, ge=1)
    expected_fingerprint: str | None = None
    title: str | None = None
    description: str | None = None
    actor: str | None = None


class ReviewRequest(VersionGuard):
    """Решение по конкретной версии карточки."""

    decision: Literal["APPROVED", "REJECTED"]
    reviewer: str | None = None
    comment: str | None = None


class BulkReviewItem(VersionGuard):
    """Элемент массового решения."""

    card_id: UUID


class BulkReviewRequest(BaseModel):
    """Массовое согласование: каждая карточка проверяется по своей версии и fingerprint."""

    decision: Literal["APPROVED", "REJECTED"]
    items: list[BulkReviewItem] = Field(min_length=1, max_length=200)
    reviewer: str | None = None


class BulkReviewResult(BaseModel):
    """Результат по одной карточке массовой операции."""

    card_id: UUID
    ok: bool
    error_code: str | None = None
    version: int | None = None


class RegenerateRequest(BaseModel):
    """Адресная перегенерация выбранных полей."""

    expected_version: int | None = Field(default=None, ge=1)
    expected_fingerprint: str | None = None
    fields: list[str] = Field(min_length=1)
    locale: Literal["ru", "en", "zh-CN"] = "ru"
    actor: str | None = None


class FieldDecisionRequest(VersionGuard):
    """Решение по кандидату обогащения."""

    decision: Literal["ACCEPT", "REJECT"]
    decided_by: str | None = None
    comment: str | None = None


class AcceptSuitableRequest(VersionGuard):
    """«Принять все подходящие» кандидаты обогащения."""

    decided_by: str | None = None


class AcceptSuitableResponse(BaseModel):
    """Результат массового принятия кандидатов."""

    accepted_item_ids: list[UUID]
    created_new_version: bool
    card: CardSummary


class AnswerRequest(BaseModel):
    """Ответ на уточнение."""

    answer_text: str = Field(min_length=1)
    question_version: int | None = Field(default=None, ge=1)


class UserRequestBody(BaseModel):
    """Свободный текстовый запрос пользователя по карточке."""

    text: str = Field(min_length=1, max_length=2000)
    target_field: str | None = None


class FxRefreshResponse(BaseModel):
    """Результат применения снимка курса к карточкам задачи."""

    snapshot_fingerprint: str
    rates: dict[str, str]
    new_versions: int
    unchanged: int


# ---------------------------------------------------------------- статические маршруты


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
    return [_summary(card) for card in rows.scalars()]


@router.get("/clarifications", response_model=list[ClarificationOut])
def get_clarifications(
    job_id: UUID,
    status: ClarificationStatus | None = None,
    session: Session = Depends(get_sync_session),
) -> list[ClarificationOut]:
    """Уточнения задачи (Mini App опрашивает список при Live Progress)."""
    return [_clarification_out(item) for item in list_clarifications(session, job_id, status)]


@router.post("/clarifications/{question_id}/answer", response_model=ClarificationOut)
def answer_question(
    question_id: str,
    body: AnswerRequest,
    session: Session = Depends(get_sync_session),
) -> ClarificationOut:
    """Идемпотентный ответ на уточнение; закрывает вопрос и ставит событие продолжения обработки."""
    item = answer_clarification(
        session, question_id, answer_text=body.answer_text, question_version=body.question_version
    )
    item = resolve_clarification(session, question_id)
    enqueue_outbox_event(
        session,
        event_type="clarification.answered",
        idempotency_key=f"clarification-answered:{item.question_id}:{item.question_version}",
        payload={"question_id": item.question_id, "target_field": item.target_field},
        processing_job_id=item.processing_job_id,
    )
    session.commit()
    return _clarification_out(item)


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
            )
            results.append(BulkReviewResult(card_id=item.card_id, ok=True, version=card.version))
        except AppError as exc:
            results.append(BulkReviewResult(card_id=item.card_id, ok=False, error_code=exc.code))
    session.commit()
    return results


@router.post("/jobs/{job_id}/fx-snapshot", response_model=FxRefreshResponse)
def refresh_fx_snapshot(
    job_id: UUID,
    session: Session = Depends(get_sync_session),
    provider: ExchangeRateProvider = Depends(get_exchange_rate_provider),
) -> FxRefreshResponse:
    """Фиксирует новый снимок курса задачи и применяет его ко всем карточкам (новые PENDING-версии)."""
    if session.get(ProcessingJob, job_id) is None:
        raise AppError(
            code="JOB_NOT_FOUND",
            message="Задача не найдена.",
            category=ErrorCategory.BUSINESS_VALIDATION,
            http_status=404,
            retryable=False,
        )
    cards = (
        session.execute(
            select(ProductCard).where(ProductCard.processing_job_id == job_id, ProductCard.is_latest.is_(True))
        )
        .scalars()
        .all()
    )
    pairs = sorted(
        {pair for card in cards for pair in required_fx_pairs((card.payload.get("price") or {}).get("currency"))}
    )
    snapshot = SnapshotExchangeRates.capture(
        provider, processing_job_id=job_id, pairs=pairs, provider_name=type(provider).__name__
    )
    snapshot.persist(session)
    results = versioning.apply_fx_snapshot_to_job(session, job_id, snapshot, actor="fx-refresh")
    session.commit()
    created = sum(1 for result in results if result.created)
    return FxRefreshResponse(
        snapshot_fingerprint=snapshot.fingerprint,
        rates=snapshot.summary()["rates"],
        new_versions=created,
        unchanged=len(results) - created,
    )


# ---------------------------------------------------------------- маршруты карточки


@router.get("/{card_id}", response_model=CardDetail)
def get_card(
    card_id: UUID,
    version: int | None = Query(default=None, ge=1),
    session: Session = Depends(get_sync_session),
    profile: ContentProfileContract = Depends(get_content_profile),
) -> CardDetail:
    """Карточка для Side-by-side Review: версия, происхождение полей, локали, кандидаты, медиа, готовность."""
    card = (
        versioning.get_card_version(session, card_id, version)
        if version is not None
        else versioning.get_latest_card(session, card_id)
    )
    return _detail(session, card, profile)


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
        )
        for row in rows
    ]


@router.get("/{card_id}/locales", response_model=list[LocaleOut])
def card_locales(card_id: UUID, session: Session = Depends(get_sync_session)) -> list[LocaleOut]:
    """Локали актуальной версии (ru/en/zh-CN) с оригиналом и меткой «Оригинал»."""
    card = versioning.get_latest_card(session, card_id)
    return [_locale_out(versioning.locale_to_dict(row)) for row in versioning.list_locales(session, card)]


@router.get("/{card_id}/media", response_model=list[MediaOut])
def card_media(card_id: UUID, session: Session = Depends(get_sync_session)) -> list[MediaOut]:
    """Медиа товара карточки с признаками основного и исключённого."""
    return _media_for_card(session, versioning.get_latest_card(session, card_id))


@router.get("/{card_id}/readiness", response_model=ReadinessReport)
def card_readiness(
    card_id: UUID,
    session: Session = Depends(get_sync_session),
    profile: ContentProfileContract = Depends(get_content_profile),
) -> ReadinessReport:
    """Предварительная Marketplace Listing Readiness."""
    card = versioning.get_latest_card(session, card_id)
    return _readiness(session, card, profile, _media_for_card(session, card))


@router.patch("/{card_id}", response_model=EditResponse)
def edit_card(card_id: UUID, body: EditCardRequest, session: Session = Depends(get_sync_session)) -> EditResponse:
    """Правка полей/цены/категории/медиа → новая версия `PENDING`; устаревший `expected_*` → 409."""
    result = versioning.edit_card(
        session,
        card_id,
        field_edits=body.fields,
        price=body.price,
        category=body.category,
        media=body.media,
        expected_version=body.expected_version,
        expected_fingerprint=body.expected_fingerprint,
        actor=body.actor,
    )
    session.commit()
    return _edit_response(result)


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
    return _edit_response(result)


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
    )
    session.commit()
    return _summary(card)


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
    return _edit_response(result)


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
        card=_summary(card),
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
    return EditResponse(created_new_version=card.version != before.version, card=_summary(card))


@router.post("/{card_id}/requests", response_model=ClarificationOut)
def user_request(
    card_id: UUID, body: UserRequestBody, session: Session = Depends(get_sync_session)
) -> ClarificationOut:
    """Свободный текстовый запрос пользователя: фиксируется как UserClarification и ставится в очередь обработки."""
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
        is_blocking=False,
    )
    answer_clarification(session, question_id, answer_text=body.text)
    item = resolve_clarification(session, question_id)
    enqueue_outbox_event(
        session,
        event_type="card.user_request",
        idempotency_key=f"card-user-request:{question_id}",
        payload={"card_id": str(card_id), "question_id": question_id, "text": body.text},
        processing_job_id=card.processing_job_id,
    )
    session.commit()
    return _clarification_out(item)
