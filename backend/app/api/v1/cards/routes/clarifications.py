"""Маршруты уточнений пользователю."""

from __future__ import annotations

from uuid import UUID

from fastapi import Depends
from sqlalchemy.orm import Session

from app.api.v1.cards import mappers
from app.api.v1.cards.router import router
from app.api.v1.cards.schemas import AnswerRequest, ClarificationOut
from app.deps import get_sync_session
from app.schemas.enums import ClarificationStatus
from app.services.clarification import answer_clarification, list_clarifications, resolve_clarification
from app.services.outbox import enqueue_outbox_event


@router.get("/clarifications", response_model=list[ClarificationOut])
def get_clarifications(
    job_id: UUID,
    status: ClarificationStatus | None = None,
    session: Session = Depends(get_sync_session),
) -> list[ClarificationOut]:
    """Уточнения задачи (Mini App опрашивает список при Live Progress)."""
    return [mappers.clarification_out(item) for item in list_clarifications(session, job_id, status)]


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
    return mappers.clarification_out(item)
