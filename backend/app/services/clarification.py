"""UserClarification: создание, идемпотентный ответ и закрытие уточняющих вопросов пользователю."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.errors import AppError, ErrorCategory
from app.models import FieldEvidence, ProcessingJob, UserClarification
from app.schemas.enums import (
    AssociationStatus,
    ClarificationStatus,
    EvidenceSourceType,
    WorkflowStatus,
)


def _error(code: str, message: str, status: int = 409) -> AppError:
    return AppError(
        code=code,
        message=message,
        category=ErrorCategory.BUSINESS_VALIDATION,
        http_status=status,
        retryable=False,
    )


def _single_uuid(values: list[Any]) -> UUID | None:
    """Единственный идентификатор области как UUID (иначе None)."""
    if len(values) != 1:
        return None
    try:
        return UUID(str(values[0]))
    except ValueError:
        return None


def get_clarification(session: Session, question_id: str) -> UserClarification:
    """Уточнение по идемпотентному `question_id` либо 404."""
    item = session.execute(
        select(UserClarification).where(UserClarification.question_id == question_id)
    ).scalar_one_or_none()
    if item is None:
        raise _error("CLARIFICATION_NOT_FOUND", "Уточнение не найдено.", 404)
    return item


def list_clarifications(
    session: Session, processing_job_id: UUID, status: ClarificationStatus | None = None
) -> list[UserClarification]:
    """Уточнения задачи в порядке создания (опционально — по статусу)."""
    stmt = select(UserClarification).where(UserClarification.processing_job_id == processing_job_id)
    if status is not None:
        stmt = stmt.where(UserClarification.status == status.value)
    return list(session.execute(stmt.order_by(UserClarification.created_at, UserClarification.question_id)).scalars())


def _open_blocking(session: Session, processing_job_id: UUID) -> list[UserClarification]:
    return [
        item
        for item in list_clarifications(session, processing_job_id)
        if item.is_blocking and item.status != ClarificationStatus.RESOLVED.value
    ]


def _sync_job(session: Session, processing_job_id: UUID) -> None:
    """Блокирующие вопросы переводят задачу в AWAITING_CLARIFICATION; закрытие последнего возвращает в PROCESSING."""
    job = session.get(ProcessingJob, processing_job_id)
    if job is None:
        return
    blocking = [item for item in _open_blocking(session, processing_job_id) if item.status == "OPEN"]
    if blocking:
        job.current_clarification_id = blocking[0].id
        job.workflow_status = WorkflowStatus.AWAITING_CLARIFICATION.value
    else:
        job.current_clarification_id = None
        if job.workflow_status == WorkflowStatus.AWAITING_CLARIFICATION.value:
            job.workflow_status = WorkflowStatus.PROCESSING.value
    session.flush()


def create_clarification(
    session: Session,
    *,
    processing_job_id: UUID,
    question_id: str,
    scope_type: str,
    question_text: str,
    scope_entity_ids: list[str] | None = None,
    target_field: str | None = None,
    reason: str | None = None,
    evidence_id: UUID | None = None,
    is_blocking: bool = True,
    answer_options: list[Any] | None = None,
    question_params: dict[str, Any] | None = None,
) -> UserClarification:
    """Создаёт вопрос идемпотентно: тот же `question_id` с тем же текстом возвращает существующий,
    с изменённым текстом — повышает `question_version` и снова открывает вопрос."""
    if not question_text.strip():
        raise _error("CLARIFICATION_EMPTY_QUESTION", "Текст вопроса не может быть пустым.", 422)
    existing = session.execute(
        select(UserClarification).where(UserClarification.question_id == question_id)
    ).scalar_one_or_none()
    options = list(answer_options or [])
    params = dict(question_params or {})
    if existing is not None:
        if existing.processing_job_id != processing_job_id:
            raise _error("CLARIFICATION_ID_CONFLICT", "question_id уже используется другой задачей.")
        if (
            existing.question_text == question_text
            and existing.answer_options == options
            and (existing.question_params or {}) == params
        ):
            return existing
        existing.question_text = question_text
        existing.answer_options = options
        existing.question_params = params
        existing.question_version += 1
        existing.status = ClarificationStatus.OPEN.value
        existing.answer_text = None
        existing.answered_at = None
        existing.resolved_at = None
        session.flush()
        _sync_job(session, processing_job_id)
        return existing
    item = UserClarification(
        question_id=question_id,
        processing_job_id=processing_job_id,
        scope_type=scope_type,
        scope_entity_ids=list(scope_entity_ids or []),
        target_field=target_field,
        reason=reason,
        question_text=question_text,
        question_params=params,
        evidence_id=evidence_id,
        is_blocking=is_blocking,
        answer_options=options,
        status=ClarificationStatus.OPEN.value,
    )
    session.add(item)
    session.flush()
    _sync_job(session, processing_job_id)
    return item


def answer_clarification(
    session: Session,
    question_id: str,
    *,
    answer_text: str,
    question_version: int | None = None,
) -> UserClarification:
    """Сохраняет ответ идемпотентно; ответ на устаревшую версию вопроса блокируется."""
    item = get_clarification(session, question_id)
    answer = answer_text.strip()
    if not answer:
        raise _error("CLARIFICATION_EMPTY_ANSWER", "Ответ не может быть пустым.", 422)
    if question_version is not None and question_version != item.question_version:
        raise _error("STALE_CLARIFICATION", "Вопрос был обновлён: ответьте на актуальную версию.")
    if item.status in {ClarificationStatus.ANSWERED.value, ClarificationStatus.RESOLVED.value}:
        if item.answer_text == answer:
            return item
        if item.status == ClarificationStatus.RESOLVED.value:
            raise _error("CLARIFICATION_ALREADY_RESOLVED", "Уточнение уже закрыто другим ответом.")
    item.answer_text = answer
    item.status = ClarificationStatus.ANSWERED.value
    item.answered_at = datetime.now(UTC)
    session.flush()
    return item


def clarifications_relevant_to_card(
    items: list[UserClarification],
    *,
    card_id: UUID,
    product_id: UUID | None,
) -> list[UserClarification]:
    """Оставляет уточнения, относящиеся к карточке: свой product/card scope или без scope.

    Job-wide media/document-вопросы (привязка фото) остаются видимыми на любой карточке —
    иначе их негде ответить. product_merge и полевые вопросы чужих товаров скрываем.
    """
    card_key = str(card_id)
    product_key = str(product_id) if product_id is not None else None
    relevant: list[UserClarification] = []
    for item in items:
        scope_ids = [str(value) for value in (item.scope_entity_ids or [])]
        scope_type = (item.scope_type or "").lower()
        if not scope_ids:
            relevant.append(item)
            continue
        if scope_type == "card" and card_key in scope_ids:
            relevant.append(item)
            continue
        if product_key is not None and product_key in scope_ids:
            relevant.append(item)
            continue
        if item.target_field == "media" or scope_type in {"media", "document"}:
            relevant.append(item)
            continue
    return relevant


def _mark_merge_clarification_obsolete(session: Session, item: UserClarification) -> None:
    """Закрывает устаревший product_merge без повторного слияния (товар уже исчез)."""
    if item.status == ClarificationStatus.RESOLVED.value:
        return
    item.answer_text = item.answer_text or "obsolete_after_merge"
    item.status = ClarificationStatus.RESOLVED.value
    item.resolved_at = datetime.now(UTC)
    if item.answered_at is None:
        item.answered_at = item.resolved_at
    session.flush()


def _obsolete_merge_clarifications_for_product(
    session: Session,
    *,
    processing_job_id: UUID,
    removed_product_id: UUID,
    keep_question_id: str,
) -> None:
    """После слияния закрывает другие OPEN product_merge, где участвовал удалённый товар."""
    from app.models import ProductMatchCandidate

    removed = str(removed_product_id)
    open_items = [
        item
        for item in list_clarifications(session, processing_job_id)
        if item.question_id != keep_question_id
        and item.target_field == "product_merge"
        and item.status != ClarificationStatus.RESOLVED.value
        and removed in [str(value) for value in (item.scope_entity_ids or [])]
    ]
    for item in open_items:
        scope = [str(value) for value in (item.scope_entity_ids or [])]
        if len(scope) >= 2:
            left_id, right_id = UUID(scope[0]), UUID(scope[1])
            candidate = session.execute(
                select(ProductMatchCandidate).where(
                    ProductMatchCandidate.processing_job_id == processing_job_id,
                    ProductMatchCandidate.left_entity_id == left_id,
                    ProductMatchCandidate.right_entity_id == right_id,
                )
            ).scalar_one_or_none()
            if candidate is not None and candidate.status == "OPEN":
                candidate.status = "OBSOLETE"
        _mark_merge_clarification_obsolete(session, item)


def _resolve_product_merge(session: Session, item: UserClarification, options: list[dict[str, Any]]) -> bool:
    """Ветка product_merge: слияние/отказ; возвращает False, если товары уже исчезли."""
    from app.models import Product, ProductMatchCandidate
    from app.services.job_pipeline.matching import merge_products

    selected = next((option for option in options if option.get("action") == item.answer_text), None)
    if selected is None:
        raise _error("CLARIFICATION_INVALID_ANSWER", "Выберите один из предложенных вариантов.", 422)
    left_id, right_id = (UUID(str(value)) for value in item.scope_entity_ids[:2])
    candidate = session.execute(
        select(ProductMatchCandidate).where(
            ProductMatchCandidate.processing_job_id == item.processing_job_id,
            ProductMatchCandidate.left_entity_id == left_id,
            ProductMatchCandidate.right_entity_id == right_id,
        )
    ).scalar_one_or_none()
    if selected["action"] != "merge":
        if candidate is not None:
            candidate.status = "REJECTED"
        return True
    target = session.get(Product, left_id)
    duplicate = session.get(Product, right_id)
    # Один из товаров уже слит ранее — закрываем вопрос без ошибки «обновите страницу».
    if target is None or duplicate is None:
        if candidate is not None and candidate.status == "OPEN":
            candidate.status = "OBSOLETE"
        _mark_merge_clarification_obsolete(session, item)
        _sync_job(session, item.processing_job_id)
        return False
    if target.processing_job_id != item.processing_job_id:
        raise _error("CLARIFICATION_STALE", "Товары изменились. Обновите страницу.")
    merge_products(session, target=target, duplicate=duplicate)
    if candidate is not None:
        candidate.status = "USER_MERGED"
    _obsolete_merge_clarifications_for_product(
        session,
        processing_job_id=item.processing_job_id,
        removed_product_id=right_id,
        keep_question_id=item.question_id,
    )
    return True


def _resolve_ambiguous_media(session: Session, item: UserClarification) -> None:
    """Ветка AMBIGUOUS_MEDIA_ASSOCIATION: привязка/игнорирование фото."""
    from app.models import Product, ProductMedia
    from app.services.job_pipeline.matching import _sync_target_cards_media

    scope_id = _single_uuid(item.scope_entity_ids)
    if scope_id is None:
        raise _error("CLARIFICATION_STALE", "Товар или фото изменились. Обновите страницу.")
    media_filter = (
        ProductMedia.id == scope_id if item.scope_type == "media" else ProductMedia.source_document_id == scope_id
    )
    unassigned_media = list(
        session.execute(
            select(ProductMedia).where(
                ProductMedia.processing_job_id == item.processing_job_id,
                media_filter,
                ProductMedia.product_id.is_(None),
            )
        ).scalars()
    )
    answer_text = item.answer_text or ""
    if answer_text == "skip":
        for media in unassigned_media:
            meta = dict(media.metadata_json or {})
            meta["ignored"] = True
            media.metadata_json = meta
        session.flush()
        return
    valid_ids = {
        str(option.get("product_id"))
        for option in item.answer_options
        if isinstance(option, dict) and option.get("product_id")
    }
    selected_raw = [part.strip() for part in answer_text.split(",") if part.strip()]
    if not selected_raw or any(val not in valid_ids for val in selected_raw):
        raise _error("CLARIFICATION_INVALID_ANSWER", "Выберите товар из списка.", 422)
    selected_ids = list(dict.fromkeys(UUID(val) for val in selected_raw))
    products_map = {
        prod.id: prod
        for prod in session.execute(
            select(Product).where(
                Product.processing_job_id == item.processing_job_id,
                Product.id.in_(selected_ids),
            )
        ).scalars()
    }
    if len(products_map) != len(selected_ids):
        raise _error("CLARIFICATION_STALE", "Товар или фото изменились. Обновите страницу.")
    first_product_id = selected_ids[0]
    for media in unassigned_media:
        media.product_id = first_product_id
        for extra_product_id in selected_ids[1:]:
            session.add(
                ProductMedia(
                    processing_job_id=media.processing_job_id,
                    product_id=extra_product_id,
                    source_document_id=media.source_document_id,
                    storage_key=media.storage_key,
                    content_sha256=media.content_sha256,
                    mime_type=media.mime_type,
                    width=media.width,
                    height=media.height,
                    derived_from_media_id=media.id,
                    metadata_json=dict(media.metadata_json or {}),
                )
            )
    session.flush()
    for target_product_id in selected_ids:
        _sync_target_cards_media(session, target_id=target_product_id, duplicate_id=target_product_id)


def _close_clarification_with_evidence(session: Session, item: UserClarification) -> None:
    """Помечает уточнение закрытым и фиксирует ответ как USER_INPUT evidence."""
    item.status = ClarificationStatus.RESOLVED.value
    item.resolved_at = datetime.now(UTC)
    if item.target_field:
        session.add(
            FieldEvidence(
                processing_job_id=item.processing_job_id,
                linked_entity_type=item.scope_type,
                linked_entity_id=_single_uuid(item.scope_entity_ids),
                target_field=item.target_field,
                association_status=AssociationStatus.CONFIRMED.value,
                source_type=EvidenceSourceType.USER_INPUT.value,
                raw_value=item.answer_text,
                normalized_candidate=item.answer_text,
                extraction_method="user_clarification",
                extra={"question_id": item.question_id, "question_version": item.question_version},
            )
        )
    session.flush()
    _sync_job(session, item.processing_job_id)


def resolve_clarification(session: Session, question_id: str) -> UserClarification:
    """Закрывает отвеченное уточнение: ответ по полю становится подтверждённым USER_INPUT evidence."""
    item = get_clarification(session, question_id)
    if item.status == ClarificationStatus.RESOLVED.value:
        return item
    if item.status != ClarificationStatus.ANSWERED.value or not item.answer_text:
        raise _error("CLARIFICATION_NOT_ANSWERED", "Сначала необходимо ответить на уточнение.")
    if item.target_field == "product_merge":
        options = [option for option in item.answer_options if isinstance(option, dict)]
        if not _resolve_product_merge(session, item, options):
            return item
    elif item.target_field == "media" and item.reason == "AMBIGUOUS_MEDIA_ASSOCIATION":
        _resolve_ambiguous_media(session, item)
    _close_clarification_with_evidence(session, item)
    return item
