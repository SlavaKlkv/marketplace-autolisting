"""Фабрики подключений к PostgreSQL: асинхронная для API и синхронная для Celery."""

from sqlalchemy import Engine, create_engine
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import Session, sessionmaker


def create_async_engine_and_session(
    database_url: str,
) -> tuple[AsyncEngine, async_sessionmaker[AsyncSession]]:
    """Создаёт асинхронный движок и фабрику сессий для HTTP API и Telegram-адаптера."""
    engine = create_async_engine(database_url, pool_pre_ping=True)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    return engine, session_factory


def create_sync_engine_and_session(sync_database_url: str) -> tuple[Engine, sessionmaker[Session]]:
    """Создаёт синхронный движок и фабрику сессий для Celery-воркеров и Alembic."""
    engine = create_engine(sync_database_url, pool_pre_ping=True)
    session_factory = sessionmaker(engine, expire_on_commit=False)
    return engine, session_factory
