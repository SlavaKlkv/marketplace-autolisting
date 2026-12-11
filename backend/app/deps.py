"""Общие FastAPI-зависимости: настройки и сессии БД."""

from collections.abc import AsyncIterator, Iterator

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.database import create_async_engine_and_session, create_sync_engine_and_session

_async_engine = None
_async_session_factory = None
_sync_engine = None
_sync_session_factory = None


def _ensure_async(settings: Settings) -> None:
    global _async_engine, _async_session_factory
    if _async_session_factory is None:
        _async_engine, _async_session_factory = create_async_engine_and_session(settings.database_url)


def _ensure_sync(settings: Settings) -> None:
    global _sync_engine, _sync_session_factory
    if _sync_session_factory is None:
        _sync_engine, _sync_session_factory = create_sync_engine_and_session(settings.sync_database_url)


async def get_async_session(settings: Settings = Depends(get_settings)) -> AsyncIterator[AsyncSession]:
    """Асинхронная сессия SQLAlchemy для HTTP handlers."""
    _ensure_async(settings)
    assert _async_session_factory is not None
    async with _async_session_factory() as session:
        yield session


def get_sync_session(settings: Settings = Depends(get_settings)) -> Iterator[Session]:
    """Синхронная сессия для сервисов, использующих sync ORM API."""
    _ensure_sync(settings)
    assert _sync_session_factory is not None
    with _sync_session_factory() as session:
        yield session


def get_request_settings(request: Request) -> Settings:
    """Достаёт Settings из app.state или создаёт новый экземпляр."""
    return getattr(request.app.state, "settings", get_settings())
