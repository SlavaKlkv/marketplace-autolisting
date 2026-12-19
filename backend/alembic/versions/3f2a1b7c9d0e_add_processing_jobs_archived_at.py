"""add archived_at to processing_jobs

Revision ID: 3f2a1b7c9d0e
Revises: 9b7f3c2a1d4e
Create Date: 2026-12-19 05:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "3f2a1b7c9d0e"
down_revision: str | Sequence[str] | None = "9b7f3c2a1d4e"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Добавляет `processing_jobs.archived_at` с индексом для фильтра/retention."""
    bind = op.get_bind()
    columns = {column["name"] for column in sa.inspect(bind).get_columns("processing_jobs")}
    if "archived_at" not in columns:
        op.add_column("processing_jobs", sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True))
    indexes = {idx["name"] for idx in sa.inspect(bind).get_indexes("processing_jobs")}
    if "ix_processing_jobs_archived_at" not in indexes:
        op.create_index("ix_processing_jobs_archived_at", "processing_jobs", ["archived_at"], unique=False)


def downgrade() -> None:
    """Откат миграции."""
    bind = op.get_bind()
    indexes = {idx["name"] for idx in sa.inspect(bind).get_indexes("processing_jobs")}
    if "ix_processing_jobs_archived_at" in indexes:
        op.drop_index("ix_processing_jobs_archived_at", table_name="processing_jobs")
    columns = {column["name"] for column in sa.inspect(bind).get_columns("processing_jobs")}
    if "archived_at" in columns:
        op.drop_column("processing_jobs", "archived_at")
