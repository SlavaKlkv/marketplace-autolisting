"""Хендлер медиа Telegram: лимит задачи и лимит Bot API ведут в Mini App с кнопкой."""

from __future__ import annotations

from collections.abc import Iterator
from types import SimpleNamespace
from typing import Any, cast

from aiogram import Router
from aiogram.types import Chat, Message, User
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.channels.telegram.handlers.media import register_media_handlers
from app.channels.telegram_session import session_store
from app.config import Settings
from app.models import Base, ProcessingJob, SourceDocument
from app.schemas.enums import ProcessingOutcome, WorkflowStatus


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


def _message(file_size: int) -> Message:
    chat = Chat(id=4242, type="private")
    user = User(id=42, is_bot=False, first_name="U")
    document = SimpleNamespace(
        file_id="file-1",
        file_name="catalog.pdf",
        file_size=file_size,
        mime_type="application/pdf",
    )
    message = SimpleNamespace(
        chat=chat,
        from_user=user,
        message_id=7,
        document=document,
        photo=None,
        video=None,
        caption=None,
        bot=None,
    )
    return cast(Message, message)


def _settings(session: Session, monkeypatch: pytest.MonkeyPatch) -> Settings:
    settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        max_file_size_mib=1024,
        max_task_size_gib=1,
        telegram_bot_download_limit_mib=20,
        telegram_webapp_url="https://app.example",
    )
    monkeypatch.setattr("app.channels.telegram.handlers.media.run_db", lambda _s, fn: fn(session))
    return settings


def _build_router(settings: Settings) -> Router:
    router = Router()
    register_media_handlers(router, settings=settings, messaging=cast(Any, SimpleNamespace()))
    return router


async def _dispatch(router: Router, message: Message) -> None:
    handler = cast(Any, router.message.handlers[0])
    await handler.callback(message)


@pytest.mark.asyncio
async def test_media_handler_asks_miniapp_when_task_size_would_exceed(
    session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Файл поверх суммарного лимита задачи — сообщение с кнопкой Mini App."""
    settings = _settings(session, monkeypatch)
    job = ProcessingJob(
        external_user_id="42",
        channel="telegram",
        telegram_update_id=1,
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
            content_sha256="d" * 64,
            storage_key="k",
            size_bytes=1024 * 1024 * 1024,
        )
    )
    session.commit()
    session_store.remember_job(4242, job.id)

    sent: list[tuple[str, Any]] = []

    async def fake_send(target: Any, text: str, *, reply_markup: Any = None, **_kw: Any) -> Message:
        sent.append((text, reply_markup))
        return cast(Message, SimpleNamespace(message_id=1))

    monkeypatch.setattr("app.channels.telegram.handlers.media.send_html", fake_send)

    await _dispatch(_build_router(settings), _message(file_size=10))

    assert sent, "должно уйти сообщение пользователю"
    text, markup = sent[-1]
    assert "суммарный лимит" in text.lower()
    assert markup is not None
    assert markup.inline_keyboard[0][0].web_app is not None
    assert str(job.id) in markup.inline_keyboard[0][0].web_app.url
    session_store.release(4242)


@pytest.mark.asyncio
async def test_media_handler_asks_miniapp_on_bot_api_limit(session: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    """Файл больше лимита Bot API — прежнее сообщение с кнопкой Mini App."""
    settings = _settings(session, monkeypatch)
    job = ProcessingJob(
        external_user_id="42",
        channel="telegram",
        telegram_update_id=2,
        workflow_status=WorkflowStatus.AWAITING_UPLOAD.value,
        processing_outcome=ProcessingOutcome.IN_PROGRESS.value,
        enrichment_settings_snapshot={},
        settings_snapshot={},
    )
    session.add(job)
    session.commit()
    session_store.remember_job(4242, job.id)
    sent: list[tuple[str, Any]] = []

    async def fake_send(target: Any, text: str, *, reply_markup: Any = None, **_kw: Any) -> Message:
        sent.append((text, reply_markup))
        return cast(Message, SimpleNamespace(message_id=1))

    monkeypatch.setattr("app.channels.telegram.handlers.media.send_html", fake_send)

    await _dispatch(_build_router(settings), _message(file_size=21 * 1024 * 1024))

    text, markup = sent[-1]
    assert "Bot API" in text
    assert markup is not None
    assert markup.inline_keyboard[0][0].web_app is not None
    assert str(job.id) in markup.inline_keyboard[0][0].web_app.url
    session_store.release(4242)
