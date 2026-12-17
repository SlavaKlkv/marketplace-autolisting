"""Тесты process-level sync engine для Celery-воркеров."""

from __future__ import annotations

import pytest
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.workers import worker_db


def test_worker_sync_engine_singleton(monkeypatch: pytest.MonkeyPatch) -> None:
    creates = 0

    def fake_create(url: str, **_kwargs: object) -> tuple[Engine, sessionmaker[Session]]:
        nonlocal creates
        creates += 1
        from sqlalchemy import create_engine

        engine = create_engine(url)
        return engine, sessionmaker(engine, expire_on_commit=False)

    monkeypatch.setattr(worker_db, "create_sync_engine_and_session", fake_create)
    monkeypatch.setattr(
        worker_db,
        "get_settings",
        lambda: type(
            "S",
            (),
            {
                "sync_database_url": "sqlite+pysqlite:///:memory:",
                "db_pool_size": 5,
                "db_max_overflow": 10,
            },
        )(),
    )
    worker_db.dispose_worker_sync_engine()
    _, first = worker_db.get_worker_sync_session_factory()
    _, second = worker_db.get_worker_sync_session_factory()
    assert first is second
    assert creates == 1
    worker_db.dispose_worker_sync_engine()
    worker_db.get_worker_sync_session_factory()
    assert creates == 2
