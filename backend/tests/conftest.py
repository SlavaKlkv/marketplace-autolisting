"""Общие настройки pytest для backend-тестов."""

from __future__ import annotations

from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.ext.compiler import compiles


@compiles(PGUUID, "sqlite")
def _compile_pg_uuid_sqlite(_type: object, _compiler: object, **_kw: object) -> str:
    """Компилирует PostgreSQL UUID в CHAR(32) для SQLite.

    В SQLite неизвестный тип ``UUID`` получает NUMERIC affinity, из-за чего
    случайный ``uuid4().hex`` вида ``<digits>e<digits>`` сохраняется как
    ``float('inf')`` и ломает десериализацию ``uuid.UUID``. ``CHAR(32)``
    гарантирует TEXT affinity.
    """
    return "CHAR(32)"
