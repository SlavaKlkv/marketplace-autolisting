"""Синхронные DB-сессии для обработчиков Telegram."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any

from sqlalchemy.orm import Session

from app.config import Settings
from app.database import create_sync_engine_and_session


@contextmanager
def session_scope(settings: Settings) -> Iterator[Session]:
    engine, factory = create_sync_engine_and_session(settings.sync_database_url)
    try:
        with factory() as session:
            yield session
    finally:
        engine.dispose()


def run_db(settings: Settings, fn: Callable[[Session], Any]) -> Any:
    with session_scope(settings) as session:
        return fn(session)
