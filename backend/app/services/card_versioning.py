"""Версионирование карточек: любая правка карточки или курса создаёт новую PENDING-версию.

Согласование (`ProductCardReview`) привязано к `card_id + version + fingerprint`. Если после
подтверждения карточка изменилась (правка пользователя, решение по кандидату, регенерация, смена
курса), создаётся новая версия `PENDING` с новым fingerprint, а попытка подтвердить или
использовать старую версию блокируется ошибкой `STALE_APPROVAL` (HTTP 409).
"""

from __future__ import annotations

import copy
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.card_content import ORIGIN_USER, CardContentAgent
from app.agents.contracts import CardContentInput
from app.domain.card_fingerprint import card_fingerprint, to_jsonable
from app.domain.fact_guard import apply_confirmed_fact
from app.domain.normalization import normalize_currency, parse_decimal_amount
from app.errors import AppError, ErrorCategory
from app.models import (
    FieldEvidence,
    FieldReviewDecision,
    FieldReviewItem,
    ProcessingJob,
    ProductCard,
    ProductCardChange,
    ProductCardLocale,
    ProductCardReview,
)
from app.providers.fx import SnapshotExchangeRates
from app.schemas.domain import ProductCardReviewContract, ProductCardVersionContract
from app.schemas.enums import (
    ApprovalStatus,
    AssociationStatus,
    EvidenceSourceType,
    FactConfirmationSource,
    WorkflowStatus,
)
from app.services.content_profile import ContentProfileContract
from app.services.localization import build_locales, price_display

EDITABLE_TEXT_FIELDS = frozenset({"title", "short_description", "description", "bullets"})
REVIEWABLE_WORKFLOW = frozenset(
    {
        WorkflowStatus.READY_FOR_REVIEW.value,
        WorkflowStatus.PARTIALLY_APPROVED.value,
        WorkflowStatus.APPROVED.value,
    }
)


def _error(code: str, message: str, status: int = 409) -> AppError:
    return AppError(
        code=code,
        message=message,
        category=ErrorCategory.BUSINESS_VALIDATION,
        http_status=status,
        retryable=False,
    )


def stale_approval_error() -> AppError:
    """Единая ошибка устаревшего подтверждения (версия или fingerprint не совпадают с актуальной)."""
    return _error(
        "STALE_APPROVAL",
        "Карточка изменилась после открытия: обновите данные и подтвердите актуальную версию.",
    )


@dataclass(slots=True)
class VersionResult:
    """Итог операции изменения: актуальная карточка и признак создания новой версии."""

    card: ProductCard
    created: bool


def to_contract(card: ProductCard) -> ProductCardVersionContract:
    """ORM-карточка → контракт версии (`card_id` + `version` + `fingerprint`)."""
    return ProductCardVersionContract(
        card_id=card.card_id,
        version=card.version,
        fingerprint=card.fingerprint,
        approval_status=ApprovalStatus(card.approval_status),
        payload=dict(card.payload),
    )


def locale_to_dict(row: ProductCardLocale) -> dict[str, Any]:
    """Строка локали → словарь, участвующий в fingerprint."""
    return {
        "locale": row.locale,
        "title": row.title,
        "description": row.description,
        "original_title": row.original_title,
        "original_description": row.original_description,
        "original_language": row.original_language,
        "is_original": row.is_original,
        "fields": copy.deepcopy(row.fields),
    }


def get_latest_card(session: Session, card_id: UUID) -> ProductCard:
    """Актуальная версия карточки либо 404."""
    card = (
        session.execute(
            select(ProductCard)
            .where(ProductCard.card_id == card_id, ProductCard.is_latest.is_(True))
            .order_by(ProductCard.version.desc())
        )
        .scalars()
        .first()
    )
    if card is None:
        raise _error("CARD_NOT_FOUND", "Карточка не найдена.", 404)
    return card


def get_card_version(session: Session, card_id: UUID, version: int) -> ProductCard:
    """Конкретная версия карточки либо 404."""
    card = session.execute(
        select(ProductCard).where(ProductCard.card_id == card_id, ProductCard.version == version)
    ).scalar_one_or_none()
    if card is None:
        raise _error("CARD_NOT_FOUND", "Версия карточки не найдена.", 404)
    return card


def list_locales(session: Session, card: ProductCard) -> list[ProductCardLocale]:
    """Локали указанной версии карточки в стабильном порядке."""
    return list(
        session.execute(
            select(ProductCardLocale)
            .where(ProductCardLocale.product_card_id == card.id)
            .order_by(ProductCardLocale.locale)
        ).scalars()
    )


def _apply_columns(card: ProductCard, payload: dict[str, Any]) -> None:
    category = payload.get("category") or {}
    card.category_code = category.get("code")
    card.category_path = category.get("path")


def _add_locales(session: Session, card: ProductCard, locales: list[dict[str, Any]]) -> None:
    for item in locales:
        session.add(
            ProductCardLocale(
                product_card_id=card.id,
                locale=item["locale"],
                title=item.get("title"),
                description=item.get("description"),
                original_title=item.get("original_title"),
                original_description=item.get("original_description"),
                original_language=item.get("original_language"),
                is_original=bool(item.get("is_original")),
                fields=item.get("fields") or {},
            )
        )
    session.flush()


def create_card(
    session: Session,
    *,
    processing_job_id: UUID,
    contract: ProductCardVersionContract,
    locales: list[dict[str, Any]] | None = None,
    product_id: UUID | None = None,
    variant_id: UUID | None = None,
    change_source: str = "GENERATION",
) -> ProductCard:
    """Сохраняет первую версию карточки со статусом PENDING и локалями; fingerprint пересчитывается."""
    payload = to_jsonable(contract.payload)
    locale_dicts = locales or []
    card = ProductCard(
        card_id=contract.card_id,
        version=1,
        fingerprint=card_fingerprint(payload, locale_dicts),
        processing_job_id=processing_job_id,
        product_id=product_id,
        variant_id=variant_id,
        approval_status=ApprovalStatus.PENDING.value,
        payload=payload,
        is_latest=True,
    )
    _apply_columns(card, payload)
    session.add(card)
    session.flush()
    _add_locales(session, card, locale_dicts)
    session.add(
        ProductCardChange(
            processing_job_id=processing_job_id,
            card_id=card.card_id,
            from_version=None,
            to_version=1,
            from_fingerprint=None,
            to_fingerprint=card.fingerprint,
            change_source=change_source,
            change_payload={},
        )
    )
    session.flush()
    return card


def _spawn_version(
    session: Session,
    current: ProductCard,
    *,
    payload: dict[str, Any],
    locales: list[dict[str, Any]],
    change_source: str,
    change_payload: dict[str, Any],
) -> ProductCard:
    """Создаёт новую PENDING-версию; предыдущая перестаёт быть актуальной."""
    new_payload = to_jsonable(payload)
    new = ProductCard(
        card_id=current.card_id,
        version=current.version + 1,
        fingerprint=card_fingerprint(new_payload, locales),
        processing_job_id=current.processing_job_id,
        product_id=current.product_id,
        variant_id=current.variant_id,
        approval_status=ApprovalStatus.PENDING.value,
        publication_status=current.publication_status,
        price_submission_status=current.price_submission_status,
        moderation_status=current.moderation_status,
        source_catalog_direction=current.source_catalog_direction,
        source_catalog_subgroup=current.source_catalog_subgroup,
        assortment_price_segment=current.assortment_price_segment,
        payload=new_payload,
        source_metadata_raw=dict(current.source_metadata_raw),
        is_latest=True,
    )
    _apply_columns(new, new_payload)
    current.is_latest = False
    session.add(new)
    session.flush()
    _add_locales(session, new, locales)
    session.add(
        ProductCardChange(
            processing_job_id=current.processing_job_id,
            card_id=current.card_id,
            from_version=current.version,
            to_version=new.version,
            from_fingerprint=current.fingerprint,
            to_fingerprint=new.fingerprint,
            change_source=change_source,
            change_payload=to_jsonable(change_payload),
        )
    )
    session.flush()
    refresh_job_review_status(session, current.processing_job_id)
    return new


def _assert_expected(current: ProductCard, version: int | None, fingerprint: str | None) -> None:
    """Правка/решение на основе устаревшей версии блокируется."""
    if version is not None and version != current.version:
        raise stale_approval_error()
    if fingerprint is not None and fingerprint != current.fingerprint:
        raise stale_approval_error()


def _current_locales(session: Session, card: ProductCard) -> list[dict[str, Any]]:
    return [locale_to_dict(row) for row in list_locales(session, card)]


def _validate_price(raw: Any) -> dict[str, str]:
    amount = parse_decimal_amount(raw.get("amount") if isinstance(raw, dict) else None)
    currency = normalize_currency(raw.get("currency") if isinstance(raw, dict) else None)
    if amount is None or currency is None:
        raise _error("INVALID_PRICE", "Цена должна содержать сумму и код валюты ISO 4217.", 422)
    return {"amount": format(amount, "f"), "currency": currency}


def edit_card(
    session: Session,
    card_id: UUID,
    *,
    field_edits: dict[str, Any] | None = None,
    locale_edits: dict[str, dict[str, Any]] | None = None,
    price: dict[str, Any] | None = None,
    category: dict[str, Any] | None = None,
    media: dict[str, Any] | None = None,
    expected_version: int | None = None,
    expected_fingerprint: str | None = None,
    actor: str | None = None,
    change_source: str = "USER_EDIT",
) -> VersionResult:
    """Применяет правку и создаёт новую PENDING-версию; правка без изменений версию не создаёт."""
    current = get_latest_card(session, card_id)
    _assert_expected(current, expected_version, expected_fingerprint)
    payload = copy.deepcopy(current.payload)
    fields: dict[str, Any] = payload.setdefault("fields", {})
    origins: dict[str, str] = payload.setdefault("field_origins", {})
    for name, value in (field_edits or {}).items():
        if name == "attributes" and isinstance(value, dict):
            attributes: dict[str, Any] = fields.setdefault("attributes", {})
            for key, attr_value in value.items():
                attributes[str(key)] = str(attr_value)
                origins[f"attributes.{key}"] = ORIGIN_USER
        elif name in EDITABLE_TEXT_FIELDS:
            fields[name] = value
            origins[name] = ORIGIN_USER
        else:
            raise _error("UNKNOWN_FIELD", f"Поле {name!r} нельзя редактировать.", 422)
    if price is not None:
        payload["price"] = _validate_price(price)
        origins["price"] = ORIGIN_USER
        # Цена изменилась — пересчёт отображаемых цен в локалях выполняется ниже
    if category is not None:
        payload["category"] = {"code": str(category["code"]), "path": str(category.get("path") or category["code"])}
        origins["category"] = ORIGIN_USER
    if media is not None:
        payload["media"] = {"primary": media.get("primary"), "excluded": list(media.get("excluded") or [])}
    locales = _current_locales(session, current)
    snapshot = SnapshotExchangeRates.load_latest(session, current.processing_job_id)
    for item in locales:
        edits = (locale_edits or {}).get(item["locale"])
        if edits:
            for key in ("title", "description"):
                if key in edits:
                    item[key] = edits[key]
            item["fields"]["user_edited"] = True
        if price is not None:
            item["fields"]["price_display"] = price_display(payload.get("price"), item["locale"], snapshot)
    unknown_locales = set(locale_edits or {}) - {item["locale"] for item in locales}
    if unknown_locales:
        raise _error("UNKNOWN_LOCALE", f"Локаль не найдена: {sorted(unknown_locales)}", 422)
    if card_fingerprint(payload, locales) == current.fingerprint:
        return VersionResult(current, created=False)
    new = _spawn_version(
        session,
        current,
        payload=payload,
        locales=locales,
        change_source=change_source,
        change_payload={
            "actor": actor,
            "fields": sorted((field_edits or {}).keys()),
            "locales": sorted((locale_edits or {}).keys()),
            "price": price is not None,
            "category": category is not None,
            "media": media is not None,
        },
    )
    return VersionResult(new, created=True)


def apply_fx_snapshot(
    session: Session,
    card_id: UUID,
    snapshot: SnapshotExchangeRates,
    *,
    actor: str | None = "system",
) -> VersionResult:
    """Применяет курс: меняет отображаемые цены и создаёт новую PENDING-версию, если снимок отличается."""
    current = get_latest_card(session, card_id)
    payload = copy.deepcopy(current.payload)
    payload["fx"] = snapshot.summary()
    locales = _current_locales(session, current)
    for item in locales:
        item["fields"]["price_display"] = price_display(payload.get("price"), item["locale"], snapshot)
    if card_fingerprint(payload, locales) == current.fingerprint:
        return VersionResult(current, created=False)
    new = _spawn_version(
        session,
        current,
        payload=payload,
        locales=locales,
        change_source="FX_CHANGE",
        change_payload={
            "actor": actor,
            "from_snapshot": (current.payload.get("fx") or {}).get("snapshot_fingerprint"),
            "to_snapshot": snapshot.fingerprint,
        },
    )
    return VersionResult(new, created=True)


def apply_fx_snapshot_to_job(
    session: Session, processing_job_id: UUID, snapshot: SnapshotExchangeRates, *, actor: str | None = "system"
) -> list[VersionResult]:
    """Применяет один снимок курса ко всем актуальным карточкам задачи."""
    cards = (
        session.execute(
            select(ProductCard).where(
                ProductCard.processing_job_id == processing_job_id, ProductCard.is_latest.is_(True)
            )
        )
        .scalars()
        .all()
    )
    return [apply_fx_snapshot(session, card.card_id, snapshot, actor=actor) for card in list(cards)]


def update_facts(
    session: Session,
    card_id: UUID,
    facts_patch: dict[str, Any],
    *,
    fact_origins: dict[str, str] | None = None,
    agent: CardContentAgent | None = None,
    expected_version: int | None = None,
    expected_fingerprint: str | None = None,
    actor: str | None = None,
    change_source: str = "FACTS_UPDATE",
    profile: ContentProfileContract | None = None,
) -> VersionResult:
    """Обновляет подтверждённые факты и инкрементально перегенерирует затронутые поля → новая PENDING-версия."""
    current = get_latest_card(session, card_id)
    _assert_expected(current, expected_version, expected_fingerprint)
    active_agent = agent or CardContentAgent(profile=profile)
    facts = {**(current.payload.get("facts") or {}), **facts_patch}
    origins_in = {**_fact_origins_from_payload(current.payload), **(fact_origins or {})}
    result = active_agent.run(
        CardContentInput(
            processing_job_id=current.processing_job_id,
            product_id=current.product_id or current.card_id,
            variant_id=current.variant_id,
            confirmed_facts=facts,
            fact_origins=origins_in,
        ),
        previous=current.payload,
        card_id=current.card_id,
        version=current.version + 1,
    )
    return _spawn_regenerated(
        session, current, result.card.payload, active_agent.profile, actor, change_source, sorted(facts_patch)
    )


def regenerate_fields(
    session: Session,
    card_id: UUID,
    fields: list[str],
    *,
    agent: CardContentAgent | None = None,
    locale: str = "ru",
    expected_version: int | None = None,
    expected_fingerprint: str | None = None,
    actor: str | None = None,
) -> VersionResult:
    """Адресная перегенерация выбранных полей из подтверждённых фактов."""
    current = get_latest_card(session, card_id)
    _assert_expected(current, expected_version, expected_fingerprint)
    active_agent = agent or CardContentAgent()
    result = active_agent.run(
        CardContentInput(
            processing_job_id=current.processing_job_id,
            product_id=current.product_id or current.card_id,
            variant_id=current.variant_id,
            confirmed_facts=dict(current.payload.get("facts") or {}),
            fact_origins=_fact_origins_from_payload(current.payload),
        ),
        locale=locale,
        previous=current.payload,
        fields=fields,
        card_id=current.card_id,
        version=current.version + 1,
    )
    return _spawn_regenerated(
        session, current, result.card.payload, active_agent.profile, actor, "REGENERATION", fields
    )


def _fact_origins_from_payload(payload: dict[str, Any]) -> dict[str, str]:
    origins = payload.get("field_origins") or {}
    return {key.removeprefix("attributes."): value for key, value in origins.items() if key.startswith("attributes.")}


def _merge_locales(old: list[dict[str, Any]], new: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Правки локалей пользователем не теряются при регенерации."""
    kept = {item["locale"]: item for item in old if item["fields"].get("user_edited")}
    return [kept.get(item["locale"], item) for item in new]


def _spawn_regenerated(
    session: Session,
    current: ProductCard,
    new_payload: dict[str, Any],
    profile: ContentProfileContract,
    actor: str | None,
    change_source: str,
    changed: list[str],
) -> VersionResult:
    payload = copy.deepcopy(new_payload)
    snapshot = SnapshotExchangeRates.load_latest(session, current.processing_job_id)
    locales = _merge_locales(
        _current_locales(session, current),
        build_locales(payload, profile=profile, snapshot=snapshot),
    )
    if card_fingerprint(payload, locales) == current.fingerprint:
        return VersionResult(current, created=False)
    new = _spawn_version(
        session,
        current,
        payload=payload,
        locales=locales,
        change_source=change_source,
        change_payload={
            "actor": actor,
            "changed": changed,
            "regenerated_fields": (payload.get("generation") or {}).get("regenerated_fields", []),
        },
    )
    return VersionResult(new, created=True)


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
) -> ProductCard:
    """Подтверждение/отклонение конкретной версии; устаревшая версия или fingerprint блокируются."""
    if decision == ApprovalStatus.PENDING:
        raise _error("INVALID_DECISION", "Решение должно быть APPROVED или REJECTED.", 422)
    current = get_latest_card(session, card_id)
    assert_review_matches(current, version, fingerprint, decision)
    current.approval_status = decision.value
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


def refresh_job_review_status(session: Session, processing_job_id: UUID) -> str | None:
    """Пересчитывает workflow_status задачи по актуальным карточкам (только на этапе согласования)."""
    job = session.get(ProcessingJob, processing_job_id)
    if job is None or job.workflow_status not in REVIEWABLE_WORKFLOW:
        return None
    statuses = list(
        session.execute(
            select(ProductCard.approval_status).where(
                ProductCard.processing_job_id == processing_job_id, ProductCard.is_latest.is_(True)
            )
        ).scalars()
    )
    approved = sum(1 for status in statuses if status == ApprovalStatus.APPROVED.value)
    if statuses and approved == len(statuses):
        job.workflow_status = WorkflowStatus.APPROVED.value
    elif approved:
        job.workflow_status = WorkflowStatus.PARTIALLY_APPROVED.value
    else:
        job.workflow_status = WorkflowStatus.READY_FOR_REVIEW.value
    session.flush()
    return job.workflow_status


def _field_item(session: Session, item_id: UUID) -> FieldReviewItem:
    item = session.get(FieldReviewItem, item_id)
    if item is None:
        raise _error("FIELD_REVIEW_NOT_FOUND", "Элемент проверки поля не найден.", 404)
    return item


def _card_for_item(session: Session, item: FieldReviewItem) -> ProductCard:
    if item.product_card_id is None:
        raise _error("FIELD_REVIEW_NO_CARD", "Элемент проверки не привязан к карточке.", 422)
    anchor = session.get(ProductCard, item.product_card_id)
    if anchor is None:
        raise _error("CARD_NOT_FOUND", "Карточка не найдена.", 404)
    return get_latest_card(session, anchor.card_id)


def _record_decision(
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


def _set_evidence_status(session: Session, item: FieldReviewItem, status: AssociationStatus) -> FieldEvidence | None:
    if item.evidence_id is None:
        return None
    evidence = session.get(FieldEvidence, item.evidence_id)
    if evidence is not None:
        evidence.association_status = status.value
    return evidence


def _accept_patch(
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
        raise _error("INVALID_DECISION", "Решение должно быть ACCEPT или REJECT.", 422)
    item = _field_item(session, item_id)
    card = _card_for_item(session, item)
    _assert_expected(card, version, fingerprint)
    if item.status != "PENDING":
        raise _error("FIELD_REVIEW_ALREADY_DECIDED", "Решение по элементу уже принято.")
    _record_decision(session, item, card, decision, decided_by, comment)
    if decision == "REJECT":
        _set_evidence_status(session, item, AssociationStatus.REJECTED)
        session.flush()
        return item, card
    evidence = _set_evidence_status(session, item, AssociationStatus.CONFIRMED)
    patch, origins = _accept_patch([item], {item.id: evidence}, dict(card.payload.get("facts") or {}))
    result = update_facts(
        session,
        card.card_id,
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
    _assert_expected(card, version, fingerprint)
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
    evidences = {item.id: _set_evidence_status(session, item, AssociationStatus.CONFIRMED) for item in items}
    for item in items:
        _record_decision(session, item, card, "ACCEPT", decided_by, "accept_suitable")
    patch, origins = _accept_patch(items, evidences, facts)
    result = update_facts(
        session,
        card_id,
        patch,
        fact_origins=origins,
        agent=agent,
        actor=decided_by,
        change_source="FIELD_REVIEW_ACCEPT_SUITABLE",
    )
    return items, result.card
