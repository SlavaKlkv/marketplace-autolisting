"""Intent-классификатор, size gate и chat ingest (мок S3)."""

from __future__ import annotations

from collections.abc import Iterator
from types import SimpleNamespace
from uuid import uuid4

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.channels.chat_ingest import file_too_large_for_bot, ingest_text_as_document, job_exceeds_task_size
from app.channels.chat_intent import TextIntent, classify_text
from app.channels.telegram_keyboards import miniapp_upload_keyboard, webapp_url
from app.config import Settings
from app.models import Base, ProcessingJob, SourceDocument
from app.schemas.enums import ProcessingOutcome, WorkflowStatus
from app.services.s3 import StoredObjectInfo


@pytest.fixture
def session() -> Iterator[Session]:
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        poolclass=StaticPool,
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(engine, expire_on_commit=False)
    with factory() as db:
        yield db
    engine.dispose()


def test_classify_product_listing() -> None:
    text = "SKU: ABC-1\nPrice: USD 12\nНазвание: Стол дубовый\nОписание: для офиса"
    assert classify_text(text) == TextIntent.PRODUCT_LISTING


def test_classify_ambiguous_gets_one_question_path() -> None:
    assert classify_text("Продаём партию светильников") == TextIntent.AMBIGUOUS


def test_classify_noise() -> None:
    assert classify_text("привет") == TextIntent.NOISE


def test_classify_help() -> None:
    assert classify_text("помощь") == TextIntent.HELP


def test_classify_edit_when_active_card() -> None:
    assert classify_text("сделай название короче пожалуйста", has_active_card=True) == TextIntent.CARD_EDIT_FREEFORM


def test_file_too_large_gate() -> None:
    settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        telegram_bot_download_limit_mib=20,
        max_file_size_mib=256,
    )
    assert file_too_large_for_bot(settings, 21 * 1024 * 1024) is True
    assert file_too_large_for_bot(settings, 5 * 1024 * 1024) is False
    assert file_too_large_for_bot(settings, None) is True


def test_job_exceeds_task_size_counts_existing_documents(session: Session) -> None:
    """Суммарный лимит задачи учитывает уже принятые SourceDocument и размер нового файла."""
    settings = Settings(_env_file=None, max_task_size_gib=1)  # type: ignore[call-arg]
    job = ProcessingJob(
        external_user_id="1",
        channel="telegram",
        telegram_update_id=102,
        workflow_status=WorkflowStatus.AWAITING_UPLOAD.value,
        processing_outcome=ProcessingOutcome.IN_PROGRESS.value,
        enrichment_settings_snapshot={},
        settings_snapshot={},
    )
    session.add(job)
    session.flush()
    session.add(
        SourceDocument(
            processing_job_id=job.id,
            original_filename="big.pdf",
            content_sha256="c" * 64,
            storage_key="k",
            size_bytes=1024 * 1024 * 1024,
        )
    )
    session.flush()

    assert job_exceeds_task_size(session, settings, job_id=job.id, additional_bytes=1) is True
    session.query(SourceDocument).delete()
    session.flush()
    assert job_exceeds_task_size(session, settings, job_id=job.id, additional_bytes=1024) is False


def test_webapp_upload_url_and_keyboard() -> None:
    job_id = uuid4()
    url = webapp_url("https://example.com/app", job_id=job_id, view="upload")
    assert f"job_id={job_id}" in url
    assert "view=upload" in url
    markup = miniapp_upload_keyboard("https://example.com/app", job_id)
    assert markup.inline_keyboard[0][0].text == "Загрузить файлы"
    assert markup.inline_keyboard[0][0].web_app is not None
    assert "view=upload" in markup.inline_keyboard[0][0].web_app.url


def test_ingest_text_as_document(session: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    settings = Settings(_env_file=None, max_file_size_mib=10)  # type: ignore[call-arg]
    job = ProcessingJob(
        external_user_id="1",
        channel="telegram",
        telegram_update_id=101,
        workflow_status=WorkflowStatus.AWAITING_UPLOAD.value,
        processing_outcome=ProcessingOutcome.IN_PROGRESS.value,
        enrichment_settings_snapshot={},
        settings_snapshot={},
    )
    session.add(job)
    session.commit()

    class FakeStorage:
        def __init__(self, *_a: object, **_k: object) -> None:
            pass

        def create_upload_session(self, **kwargs: object) -> SimpleNamespace:
            return SimpleNamespace(
                upload_session_id="sess",
                object_key=f"quarantine/{kwargs['job_id']}/sess/chat_message.txt",
                bucket="q",
                upload_url="",
                headers={},
                multipart=False,
                upload_id=None,
            )

        def put_object_bytes(self, **_kwargs: object) -> None:
            return None

        def validate_quarantine_object(self, **kwargs: object) -> StoredObjectInfo:
            return StoredObjectInfo(
                bucket="q",
                key=str(kwargs["key"]),
                version_id="v1",
                etag=None,
                size_bytes=12,
                content_sha256="a" * 64,
                detected_format="TXT",
                detected_mime="text/plain",
            )

        def get_object_bytes(self, **_kwargs: object) -> bytes:
            return b"hello product"

    class FakeScanner:
        def __init__(self, *_a: object, **_k: object) -> None:
            pass

        def scan_bytes(self, _payload: bytes) -> object:
            from app.schemas.enums import ScanStatus

            return ScanStatus.CLEAN

        def scan_bytes_detailed(self, _payload: bytes) -> object:
            from app.schemas.enums import ScanStatus
            from app.services.clamav import ScanResult

            return ScanResult(ScanStatus.CLEAN)

    monkeypatch.setattr("app.channels.chat_ingest.S3StorageService", FakeStorage)
    monkeypatch.setattr("app.services.upload_finalize.S3StorageService", FakeStorage)
    monkeypatch.setattr("app.services.upload_finalize.ClamAVScanner", FakeScanner)

    doc = ingest_text_as_document(session, settings, job=job, text="SKU: X\nPrice: 1 USD")
    session.refresh(job)
    assert doc.original_filename == "chat_message.txt"
    assert job.workflow_status == WorkflowStatus.PROCESSING.value
