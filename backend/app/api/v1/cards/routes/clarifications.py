"""Маршруты уточнений пользователю."""

from __future__ import annotations

from typing import Annotated, Any
from uuid import UUID

from botocore.exceptions import ClientError
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.cards import mappers
from app.api.v1.cards.schemas import AnswerRequest, ClarificationOut
from app.api.v1.stage5_deps import get_media_storage, get_request_locale, get_text_translator
from app.config import Settings, get_settings
from app.deps import get_sync_session
from app.models import ProcessingJob, ProductMedia
from app.schemas.enums import ClarificationStatus
from app.services.clarification import (
    answer_clarification,
    get_clarification,
    list_clarifications,
    resolve_clarification,
)
from app.services.job_finalize import maybe_enqueue_finalize_if_matching
from app.services.outbox import enqueue_outbox_event
from app.services.s3 import S3StorageService

router = APIRouter(prefix="/cards", tags=["cards · clarifications"])


@router.get("/clarifications", response_model=list[ClarificationOut])
def get_clarifications(
    job_id: UUID,
    status: ClarificationStatus | None = None,
    session: Session = Depends(get_sync_session),
    request_locale: Annotated[str | None, Depends(get_request_locale)] = None,
    translator: Annotated[Any, Depends(get_text_translator)] = None,
) -> list[ClarificationOut]:
    """Уточнения задачи (Mini App опрашивает список при Live Progress)."""
    return [
        mappers.clarification_out(item, locale=request_locale, translator=translator)
        for item in list_clarifications(session, job_id, status)
    ]


@router.get("/clarifications/{question_id}/preview")
def get_clarification_preview(
    question_id: str,
    side: str = Query(default="left", pattern="^(left|right)$"),
    session: Session = Depends(get_sync_session),
    settings: Settings = Depends(get_settings),
    storage: S3StorageService = Depends(get_media_storage),
) -> Response:
    """Показывает фото спорного товара или непривязанное изображение."""
    question = get_clarification(session, question_id)
    if question.scope_type == "media":
        media_filter = ProductMedia.id == UUID(str(question.scope_entity_ids[0]))
    elif question.target_field == "product_merge" and len(question.scope_entity_ids) >= 2:
        index = 0 if side == "left" else 1
        media_filter = ProductMedia.product_id == UUID(str(question.scope_entity_ids[index]))
    else:
        raise HTTPException(status_code=404, detail="Фото уточнения не найдено")
    media = session.execute(
        select(ProductMedia)
        .where(ProductMedia.processing_job_id == question.processing_job_id, media_filter)
        .order_by(ProductMedia.created_at)
        .limit(1)
    ).scalar_one_or_none()
    if media is None:
        raise HTTPException(status_code=404, detail="Фото уточнения не найдено")
    for bucket in (settings.s3_storage_bucket, settings.s3_quarantine_bucket):
        try:
            data = storage.get_object_bytes(bucket=bucket, key=media.storage_key)
            return Response(content=data, media_type=media.mime_type or "application/octet-stream")
        except ClientError:
            continue
    raise HTTPException(status_code=404, detail="Фото уточнения не найдено")


@router.post("/clarifications/{question_id}/answer", response_model=ClarificationOut)
def answer_question(
    question_id: str,
    body: AnswerRequest,
    session: Session = Depends(get_sync_session),
    request_locale: Annotated[str | None, Depends(get_request_locale)] = None,
    translator: Annotated[Any, Depends(get_text_translator)] = None,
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
    job = session.get(ProcessingJob, item.processing_job_id)
    if job is not None:
        maybe_enqueue_finalize_if_matching(session, job)
    session.commit()
    return mappers.clarification_out(item, locale=request_locale, translator=translator)
