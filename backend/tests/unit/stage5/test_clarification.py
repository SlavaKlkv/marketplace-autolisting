"""UserClarification: идемпотентное создание, ответ, закрытие и влияние на статус задачи."""

from __future__ import annotations

from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.errors import AppError
from app.models import FieldEvidence, ProcessingJob, UserClarification
from app.schemas.enums import ClarificationStatus
from app.services.clarification import (
    answer_clarification,
    create_clarification,
    get_clarification,
    list_clarifications,
    resolve_clarification,
)


def _create(session: Session, job: ProcessingJob, question_id: str = "q1", **kwargs: object) -> UserClarification:
    params: dict[str, object] = {
        "processing_job_id": job.id,
        "question_id": question_id,
        "scope_type": "PRODUCT",
        "question_text": "Какой цвет?",
        "target_field": "color",
    }
    params.update(kwargs)
    return create_clarification(session, **params)  # type: ignore[arg-type]


def test_create_is_idempotent_and_blocks_job(session: Session, job: ProcessingJob) -> None:
    first = _create(session, job)
    assert first.status == "OPEN" and first.question_version == 1
    assert job.workflow_status == "AWAITING_CLARIFICATION" and job.current_clarification_id == first.id
    assert _create(session, job).id == first.id
    assert len(list_clarifications(session, job.id)) == 1


def test_changed_question_bumps_version_and_reopens(session: Session, job: ProcessingJob) -> None:
    item = _create(session, job)
    answer_clarification(session, "q1", answer_text="чёрный")
    changed = _create(session, job, question_text="Какой цвет и материал?", answer_options=["чёрный", "белый"])
    assert changed.id == item.id
    assert (changed.question_version, changed.status, changed.answer_text) == (2, "OPEN", None)
    assert changed.answer_options == ["чёрный", "белый"]


def test_create_validation_and_conflicts(session: Session, job: ProcessingJob) -> None:
    with pytest.raises(AppError) as empty:
        _create(session, job, question_text="  ")
    assert empty.value.code == "CLARIFICATION_EMPTY_QUESTION"
    _create(session, job)
    other = ProcessingJob()
    session.add(other)
    session.commit()
    with pytest.raises(AppError) as conflict:
        _create(session, other)
    assert conflict.value.code == "CLARIFICATION_ID_CONFLICT"
    with pytest.raises(AppError) as missing:
        get_clarification(session, "nope")
    assert missing.value.http_status == 404


def test_answer_is_idempotent_and_stale_version_blocked(session: Session, job: ProcessingJob) -> None:
    _create(session, job)
    first = answer_clarification(session, "q1", answer_text=" чёрный ", question_version=1)
    assert (first.status, first.answer_text) == ("ANSWERED", "чёрный")
    stamp = first.answered_at
    assert answer_clarification(session, "q1", answer_text="чёрный").answered_at == stamp
    # До закрытия ответ можно исправить
    assert answer_clarification(session, "q1", answer_text="белый").answer_text == "белый"
    with pytest.raises(AppError) as stale:
        answer_clarification(session, "q1", answer_text="серый", question_version=5)
    assert stale.value.code == "STALE_CLARIFICATION"
    with pytest.raises(AppError) as blank:
        answer_clarification(session, "q1", answer_text="   ")
    assert blank.value.code == "CLARIFICATION_EMPTY_ANSWER"


def test_resolve_creates_user_evidence_and_unblocks_job(session: Session, job: ProcessingJob) -> None:
    product_id = uuid4()
    _create(session, job, scope_entity_ids=[str(product_id)])
    with pytest.raises(AppError) as early:
        resolve_clarification(session, "q1")
    assert early.value.code == "CLARIFICATION_NOT_ANSWERED"
    answer_clarification(session, "q1", answer_text="чёрный")
    resolved = resolve_clarification(session, "q1")
    assert resolved.status == "RESOLVED" and resolved.resolved_at is not None
    evidence = session.execute(select(FieldEvidence)).scalar_one()
    assert (evidence.source_type, evidence.association_status) == ("USER_INPUT", "CONFIRMED")
    assert (evidence.target_field, evidence.normalized_candidate) == ("color", "чёрный")
    assert evidence.linked_entity_id == product_id
    assert job.workflow_status == "PROCESSING" and job.current_clarification_id is None
    assert resolve_clarification(session, "q1").id == resolved.id  # идемпотентно
    assert len(session.execute(select(FieldEvidence)).scalars().all()) == 1
    with pytest.raises(AppError) as closed:
        answer_clarification(session, "q1", answer_text="красный")
    assert closed.value.code == "CLARIFICATION_ALREADY_RESOLVED"
    assert answer_clarification(session, "q1", answer_text="чёрный").status == "RESOLVED"


def test_non_blocking_and_multiple_questions(session: Session, job: ProcessingJob) -> None:
    job.workflow_status = "PROCESSING"
    optional = _create(session, job, "opt", is_blocking=False, target_field=None, scope_entity_ids=["not-a-uuid", "x"])
    assert job.workflow_status == "PROCESSING" and job.current_clarification_id is None
    _create(session, job, "b1")
    _create(session, job, "b2", scope_entity_ids=["not-a-uuid"])
    answer_clarification(session, "b1", answer_text="a")
    resolve_clarification(session, "b1")
    # Остался блокирующий b2 — задача ждёт ответа
    assert job.workflow_status == "AWAITING_CLARIFICATION"
    assert job.current_clarification_id == get_clarification(session, "b2").id
    answer_clarification(session, "b2", answer_text="b")
    resolve_clarification(session, "b2")
    assert job.workflow_status == "PROCESSING"
    answer_clarification(session, "opt", answer_text="x")
    assert resolve_clarification(session, "opt").id == optional.id
    open_items = list_clarifications(session, job.id, ClarificationStatus.RESOLVED)
    assert {item.question_id for item in open_items} == {"b1", "b2", "opt"}
