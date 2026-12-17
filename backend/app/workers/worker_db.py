"""Process-level sync SQLAlchemy engine для Celery-воркеров и OutboxDispatcher."""

from __future__ import annotations

from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.config import get_settings
from app.database import create_sync_engine_and_session

_engine: Engine | None = None
_session_factory: sessionmaker[Session] | None = None
_bound_url: str | None = None


def get_worker_sync_session_factory() -> tuple[Engine, sessionmaker[Session]]:
    """Возвращает переиспользуемый движок и фабрику сессий в рамках процесса воркера."""
    global _engine, _session_factory, _bound_url
    settings = get_settings()
    url = settings.sync_database_url
    if _session_factory is None or _bound_url != url:
        dispose_worker_sync_engine()
        _engine, _session_factory = create_sync_engine_and_session(
            url,
            pool_size=settings.db_pool_size,
            max_overflow=settings.db_max_overflow,
        )
        _bound_url = url
    assert _engine is not None and _session_factory is not None
    return _engine, _session_factory


def dispose_worker_sync_engine() -> None:
    """Закрывает пул соединений (shutdown воркера / тесты)."""
    global _engine, _session_factory, _bound_url
    if _engine is not None:
        _engine.dispose()
    _engine = None
    _session_factory = None
    _bound_url = None
