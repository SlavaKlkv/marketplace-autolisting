"""Межпроцессные PostgreSQL advisory locks без открытой SQL-транзакции во время HTTP I/O."""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from contextlib import contextmanager
import hashlib
import threading
from typing import Any

from sqlalchemy import Engine, create_engine, text
from sqlalchemy.engine import make_url

from app.errors import AppError, ErrorCategory

_lock_engines: dict[str, Engine] = {}
_lock_engines_guard = threading.Lock()
_local_locks: dict[tuple[str, str], threading.Lock] = {}
_local_locks_guard = threading.Lock()


class AdvisoryLockBusyError(AppError):
    """Ресурс уже заблокирован другим оператором или воркером."""

    def __init__(self, resource_id: str, scope: str = "card") -> None:
        super().__init__(
            code="resource_busy",
            message=f"Ресурс {scope}:{resource_id} сейчас обновляется другим процессом. Повторите позже.",
            category=ErrorCategory.BUSINESS_VALIDATION,
            http_status=409,
            retryable=True,
        )
        self.scope = scope
        self.resource_id = resource_id


def _advisory_key(scope: str, resource_id: str) -> int:
    """Вычисляет детерминированный 64-битный signed ключ для pg_try_advisory_lock."""
    digest = hashlib.sha256(f"mpa-lock:{scope}:{resource_id}".encode()).digest()[:8]
    return int.from_bytes(digest, "big", signed=True)


def _get_lock_engine(database_url: str) -> Engine:
    """Возвращает отдельный пул соединений AUTOCOMMIT для session-level advisory locks."""
    with _lock_engines_guard:
        engine = _lock_engines.get(database_url)
        if engine is None:
            engine = create_engine(
                database_url,
                isolation_level="AUTOCOMMIT",
                pool_pre_ping=True,
                pool_size=4,
                max_overflow=8,
            )
            _lock_engines[database_url] = engine
        return engine


def close_lock_engines() -> None:
    """Освобождает пул блокировок при остановке приложения."""
    with _lock_engines_guard:
        engines = list(_lock_engines.values())
        _lock_engines.clear()
    with _local_locks_guard:
        _local_locks.clear()
    for engine in engines:
        engine.dispose()


def resolve_lock_database_url(session: Any, fallback_url: str) -> str:
    """Возвращает URL БД из активной SQLAlchemy-сессии (или fallback_url)."""
    bind = getattr(session, "bind", None)
    url = getattr(bind, "url", None)
    if url is not None and hasattr(url, "render_as_string"):
        return str(url.render_as_string(hide_password=False))
    return fallback_url


@contextmanager
def advisory_locks(
    database_url: str,
    resource_ids: Sequence[str],
    *,
    scope: str = "card",
) -> Iterator[None]:
    """Держит session-level advisory locks без открытой SQL-транзакции.

    Идентификаторы сортируются детерминированно для предотвращения deadlock.
    Для SQLite (в unit/API-тестах) используется локальный non-blocking threading.Lock.
    """
    unique_ids = sorted({str(rid) for rid in resource_ids if str(rid).strip()})
    if not unique_ids:
        yield
        return

    parsed = make_url(database_url)
    if parsed.get_backend_name() == "sqlite":
        acquired_local: list[threading.Lock] = []
        try:
            for rid in unique_ids:
                with _local_locks_guard:
                    lock = _local_locks.setdefault((scope, rid), threading.Lock())
                if not lock.acquire(blocking=False):
                    raise AdvisoryLockBusyError(rid, scope=scope)
                acquired_local.append(lock)
            yield
        finally:
            for lock in reversed(acquired_local):
                lock.release()
        return

    engine = _get_lock_engine(database_url)
    acquired_keys: list[int] = []
    with engine.connect() as conn:
        try:
            for rid in unique_ids:
                key = _advisory_key(scope, rid)
                got_lock = bool(conn.execute(text("SELECT pg_try_advisory_lock(:k)"), {"k": key}).scalar())
                if not got_lock:
                    raise AdvisoryLockBusyError(rid, scope=scope)
                acquired_keys.append(key)
            yield
        finally:
            for key in reversed(acquired_keys):
                conn.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": key})
