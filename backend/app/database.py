"""Фабрики подключений к PostgreSQL: асинхронная для API и синхронная для Celery."""

from sqlalchemy import Engine, create_engine
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import Session, sessionmaker

# Дефолты пула: синхронизация с `settings.*_pool_size` / `*_max_overflow` в `config.py`.
_DEFAULT_POOL_SIZE = 10
_DEFAULT_MAX_OVERFLOW = 20


def _pool_kwargs(database_url: str, pool_size: int | None, max_overflow: int | None) -> dict[str, int]:
    """Параметры пула для URL; для SQLite in-memory пул не настраивается."""
    if database_url.startswith("sqlite"):
        return {}
    return {
        "pool_size": max(1, pool_size if pool_size is not None else _DEFAULT_POOL_SIZE),
        "max_overflow": max(0, max_overflow if max_overflow is not None else _DEFAULT_MAX_OVERFLOW),
    }


def create_async_engine_and_session(
    database_url: str,
    *,
    pool_size: int | None = None,
    max_overflow: int | None = None,
) -> tuple[AsyncEngine, async_sessionmaker[AsyncSession]]:
    """Создаёт асинхронный движок и фабрику сессий для HTTP API и Telegram-адаптера."""
    engine = create_async_engine(
        database_url,
        pool_pre_ping=True,
        **_pool_kwargs(database_url, pool_size, max_overflow),
    )
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    return engine, session_factory


def create_sync_engine_and_session(
    sync_database_url: str,
    *,
    pool_size: int | None = None,
    max_overflow: int | None = None,
) -> tuple[Engine, sessionmaker[Session]]:
    """Создаёт синхронный движок и фабрику сессий для Celery-воркеров и Alembic."""
    engine = create_engine(
        sync_database_url,
        pool_pre_ping=True,
        **_pool_kwargs(sync_database_url, pool_size, max_overflow),
    )
    session_factory = sessionmaker(engine, expire_on_commit=False)
    return engine, session_factory
