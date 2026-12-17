"""Общие FastAPI-зависимости: настройки и сессии БД."""

from collections.abc import AsyncIterator, Iterator

from fastapi import Depends, Request
from sqlalchemy import Engine
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.database import create_async_engine_and_session, create_sync_engine_and_session

_async_engine = None
_async_session_factory = None
_sync_engine = None
_sync_session_factory = None
_bound_sync_url: str | None = None


def _ensure_async(settings: Settings) -> None:
    global _async_engine, _async_session_factory
    if _async_session_factory is None:
        _async_engine, _async_session_factory = create_async_engine_and_session(
            settings.database_url,
            pool_size=settings.db_pool_size,
            max_overflow=settings.db_max_overflow,
        )


def _ensure_sync(settings: Settings) -> None:
    global _sync_engine, _sync_session_factory, _bound_sync_url
    url = settings.sync_database_url
    if _sync_session_factory is None or _bound_sync_url != url:
        if _sync_engine is not None:
            _sync_engine.dispose()
        _sync_engine, _sync_session_factory = create_sync_engine_and_session(
            url,
            pool_size=settings.db_pool_size,
            max_overflow=settings.db_max_overflow,
        )
        _bound_sync_url = url


def borrow_sync_engine(settings: Settings) -> Engine:
    """Возвращает process-level sync engine без создания нового пула (health и прочие пробы)."""
    _ensure_sync(settings)
    assert _sync_engine is not None
    return _sync_engine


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
