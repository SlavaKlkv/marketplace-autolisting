"""Повторный finalize после новых файлов и доставка pipeline-уточнений в чат."""

from __future__ import annotations

from collections.abc import Callable
from types import SimpleNamespace
from typing import cast
from unittest.mock import patch
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.channels.telegram_keyboards import pipeline_clarify_keyboard
from app.channels.telegram_media import load_card_primary_image, load_clarification_image
from app.channels.telegram_pipeline_clarify import (
    answer_pipeline_clarification,
    clarification_options,
    open_clarifications_for_chat,
)
from app.channels.telegram_session import ChatSessionStore
from app.config import Settings
from app.models import OutboxEvent, ProcessingJob, ProductCard, ProductMedia, SourceDocument, UserClarification
from app.services.clarification import create_clarification
from app.services.job_finalize import enqueue_job_finalize_products, maybe_enqueue_finalize_if_matching
from app.services.s3 import S3StorageService
from app.workers.stages.helpers import _finish_document


def test_finish_document_reenqueues_finalize_after_prior_finalize(
    session: Session, make_job_and_doc: Callable[..., tuple[ProcessingJob, SourceDocument]]
) -> None:
    """Второй круг файлов получает новый outbox finalize, а не «тихий» MATCHING."""
    job, first = make_job_and_doc()
    job.settings_snapshot = {"expected_files": 1, "finished_documents": []}
    session.commit()
    _finish_document(session, job_id=job.id, document_id=first.id, failed=False)
    session.refresh(job)
    assert job.workflow_status == "MATCHING"
    first_events = list(
        session.execute(select(OutboxEvent).where(OutboxEvent.event_type == "job.finalize_products")).scalars()
    )
    assert len(first_events) == 1
    first_key = first_events[0].idempotency_key

    # Имитация: finalize уже отработал, пользователь докинул файл.
    job.workflow_status = "PROCESSING"
    second = SourceDocument(
        processing_job_id=job.id,
        original_filename="second.jpg",
        content_sha256="c" * 64,
        storage_key="quarantine/second.jpg",
        size_bytes=64,
        scan_status="CLEAN",
    )
    session.add(second)
    snap = dict(job.settings_snapshot or {})
    snap["expected_files"] = 2
    job.settings_snapshot = snap
    session.commit()

    _finish_document(session, job_id=job.id, document_id=second.id, failed=False)
    session.refresh(job)
    assert job.workflow_status == "MATCHING"
    events = list(
        session.execute(select(OutboxEvent).where(OutboxEvent.event_type == "job.finalize_products")).scalars()
    )
    assert len(events) == 2
    assert {event.idempotency_key for event in events} == {first_key, events[1].idempotency_key}
    assert events[0].idempotency_key != events[1].idempotency_key


def test_maybe_enqueue_finalize_only_once_per_finished_set(
    session: Session, make_job_and_doc: Callable[..., tuple[ProcessingJob, SourceDocument]]
) -> None:
    job, document = make_job_and_doc()
    job.workflow_status = "MATCHING"
    job.settings_snapshot = {"finished_documents": [str(document.id)]}
    session.commit()

    first = maybe_enqueue_finalize_if_matching(session, job)
    second = maybe_enqueue_finalize_if_matching(session, job)
    assert first is not None
    assert second is None
    assert session.query(OutboxEvent).filter_by(event_type="job.finalize_products").count() == 1


def test_enqueue_job_finalize_bumps_generation(
    session: Session, make_job_and_doc: Callable[..., tuple[ProcessingJob, SourceDocument]]
) -> None:
    job, _document = make_job_and_doc()
    enqueue_job_finalize_products(session, job)
    enqueue_job_finalize_products(session, job)
    session.commit()
    finalize_events = session.execute(
        select(OutboxEvent).where(OutboxEvent.event_type == "job.finalize_products")
    ).scalars()
    keys = [event.idempotency_key for event in finalize_events]
    assert keys == [f"job.finalize_products:{job.id}:1", f"job.finalize_products:{job.id}:2"]


def test_open_clarifications_for_chat_and_answer(
    session: Session, make_job_and_doc: Callable[..., tuple[ProcessingJob, SourceDocument]]
) -> None:
    job, _document = make_job_and_doc()
    product_a = "11111111-1111-1111-1111-111111111111"
    product_b = "22222222-2222-2222-2222-222222222222"
    create_clarification(
        session,
        processing_job_id=job.id,
        question_id="media-assign:demo",
        scope_type="document",
        scope_entity_ids=[str(_document.id)],
        target_field="media",
        reason="AMBIGUOUS_MEDIA_ASSOCIATION",
        question_text="К какому товару относится фото?",
        is_blocking=False,
        answer_options=[
            {"product_id": product_a, "label": "Наушники"},
            {"product_id": product_b, "label": "Кухня"},
            {"action": "skip", "label": "Не товар / пропустить"},
        ],
    )
    session.commit()

    views = open_clarifications_for_chat(session, job.id)
    assert len(views) == 1
    assert [opt.label for opt in views[0].options] == ["Наушники", "Кухня", "Не товар / пропустить"]
    assert [opt.answer_text for opt in views[0].options] == [product_a, product_b, "skip"]

    item = session.execute(
        select(UserClarification).where(UserClarification.question_id == "media-assign:demo")
    ).scalar_one()
    opts = clarification_options(item)
    assert opts[-1].answer_text == "skip"

    job.workflow_status = "MATCHING"
    session.commit()
    answer_pipeline_clarification(
        session,
        job_id=job.id,
        question_id="media-assign:demo",
        answer_text="skip",
    )
    session.refresh(job)
    refreshed = session.execute(
        select(UserClarification).where(UserClarification.question_id == "media-assign:demo")
    ).scalar_one()
    assert refreshed.status == "RESOLVED"
    assert session.query(OutboxEvent).filter_by(event_type="job.finalize_products").count() == 1


def test_open_clarifications_loads_image_bytes(
    session: Session, make_job_and_doc: Callable[..., tuple[ProcessingJob, SourceDocument]]
) -> None:
    job, document = make_job_and_doc(filename="kettle.jpg")
    media = ProductMedia(
        processing_job_id=job.id,
        source_document_id=document.id,
        storage_key="storage/kettle.jpg",
        content_sha256="d" * 64,
        mime_type="image/jpeg",
        metadata_json={},
    )
    session.add(media)
    create_clarification(
        session,
        processing_job_id=job.id,
        question_id="media-assign:kettle",
        scope_type="document",
        scope_entity_ids=[str(document.id)],
        target_field="media",
        reason="AMBIGUOUS_MEDIA_ASSOCIATION",
        question_text="К какому товару относится фото?",
        is_blocking=False,
        answer_options=[{"product_id": "11111111-1111-1111-1111-111111111111", "label": "Чайник"}],
    )
    session.commit()

    settings = Settings(_env_file=None)  # type: ignore[call-arg]
    fake_storage = cast(
        S3StorageService,
        SimpleNamespace(get_object_bytes=lambda **_kwargs: b"fake-jpeg"),
    )
    with patch("app.channels.telegram_media.S3StorageService", return_value=fake_storage):
        views = open_clarifications_for_chat(session, job.id, settings=settings, with_images=True)
    assert len(views) == 1
    assert views[0].image_bytes == b"fake-jpeg"
    assert views[0].image_filename == "kettle.jpg"

    loaded = load_clarification_image(
        session,
        settings,
        session.execute(select(UserClarification)).scalar_one(),
        storage=fake_storage,
    )
    assert loaded == (b"fake-jpeg", "kettle.jpg")


def test_load_card_primary_image(
    session: Session, make_job_and_doc: Callable[..., tuple[ProcessingJob, SourceDocument]]
) -> None:
    job, _document = make_job_and_doc()
    media = ProductMedia(
        processing_job_id=job.id,
        storage_key="storage/card.jpg",
        content_sha256="e" * 64,
        mime_type="image/jpeg",
        metadata_json={},
    )
    session.add(media)
    session.flush()
    card = ProductCard(
        card_id=uuid4(),
        version=1,
        fingerprint="fp",
        processing_job_id=job.id,
        payload={"media": {"primary": str(media.id)}, "title": "Чайник"},
    )
    session.add(card)
    session.commit()

    settings = Settings(_env_file=None)  # type: ignore[call-arg]
    fake_storage = cast(
        S3StorageService,
        SimpleNamespace(get_object_bytes=lambda **_kwargs: b"card-jpeg"),
    )
    assert load_card_primary_image(session, settings, card, storage=fake_storage) == (b"card-jpeg", "card.jpg")


def test_pipeline_clarify_keyboard_and_session_token() -> None:
    store = ChatSessionStore()
    chat_id = 42
    from uuid import uuid4

    job_id = uuid4()
    token = store.stash_pipeline_clarify(
        chat_id,
        job_id=job_id,
        question_id="q1",
        question_version=1,
        answers=["a", "b"],
    )
    assert token is not None
    assert (
        store.stash_pipeline_clarify(
            chat_id,
            job_id=job_id,
            question_id="q1",
            question_version=1,
            answers=["a", "b"],
        )
        is None
    )
    markup = pipeline_clarify_keyboard(token, ["Наушники", "Кухня"])
    assert markup.inline_keyboard[0][0].callback_data == f"pcq:{token}:0"
    pending = store.take_pipeline_clarify(chat_id, token)
    assert pending is not None
    assert pending.answers == ("a", "b")
