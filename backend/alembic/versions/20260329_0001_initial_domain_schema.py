"""Начальная схема доменной модели и справочников.

Revision ID: 20260329_0001
Revises:
Create Date: 2026-03-29
"""

from __future__ import annotations

from collections.abc import Sequence
from uuid import uuid4

import sqlalchemy as sa

from alembic import op
from app.models import Base

revision: str = "20260329_0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


SEED_DIRECTIONS = (
    ("BATHROOM_FIXTURES", "Сантехника"),
    ("FURNITURE", "Мебель"),
    ("HARDWARE_BUILDING_MATERIALS", "Строительные материалы и крепёж"),
)
SEED_SUBGROUPS = (("OFFICE_FURNITURE", "Офисная мебель", "FURNITURE"),)
SEED_SEGMENTS = (
    ("MID_RANGE", "Средний сегмент"),
    ("MID_TO_HIGH_END", "Средний+/премиум"),
)


def upgrade() -> None:
    """Создаёт все таблицы ORM и начальные значения расширяемых справочников."""
    bind = op.get_bind()
    Base.metadata.create_all(bind=bind)

    directions = sa.table(
        "source_catalog_directions",
        sa.column("id", sa.Uuid()),
        sa.column("code", sa.String()),
        sa.column("title", sa.String()),
        sa.column("is_active", sa.Boolean()),
    )
    subgroups = sa.table(
        "source_catalog_subgroups",
        sa.column("id", sa.Uuid()),
        sa.column("code", sa.String()),
        sa.column("title", sa.String()),
        sa.column("direction_code", sa.String()),
        sa.column("is_active", sa.Boolean()),
    )
    segments = sa.table(
        "assortment_price_segments",
        sa.column("id", sa.Uuid()),
        sa.column("code", sa.String()),
        sa.column("title", sa.String()),
        sa.column("is_active", sa.Boolean()),
    )

    op.bulk_insert(
        directions,
        [
            {"id": uuid4(), "code": code, "title": title, "is_active": True}
            for code, title in SEED_DIRECTIONS
        ],
    )
    op.bulk_insert(
        subgroups,
        [
            {
                "id": uuid4(),
                "code": code,
                "title": title,
                "direction_code": direction,
                "is_active": True,
            }
            for code, title, direction in SEED_SUBGROUPS
        ],
    )
    op.bulk_insert(
        segments,
        [
            {"id": uuid4(), "code": code, "title": title, "is_active": True}
            for code, title in SEED_SEGMENTS
        ],
    )


def downgrade() -> None:
    """Удаляет все таблицы начальной схемы."""
    bind = op.get_bind()
    Base.metadata.drop_all(bind=bind)
