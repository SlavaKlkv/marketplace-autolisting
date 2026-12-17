"""add question_params to user_clarifications

Revision ID: 9b7f3c2a1d4e
Revises: 6cd587a0fb14
Create Date: 2026-12-17 21:55:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "9b7f3c2a1d4e"
down_revision: str | Sequence[str] | None = "6cd587a0fb14"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Добавляет колонку `question_params` для локализации шаблона вопроса."""
    bind = op.get_bind()
    columns = {column["name"] for column in sa.inspect(bind).get_columns("user_clarifications")}
    if "question_params" not in columns:
        op.add_column(
            "user_clarifications",
            sa.Column(
                "question_params",
                postgresql.JSONB(astext_type=sa.Text()),
                server_default=sa.text("'{}'::jsonb"),
                nullable=False,
            ),
        )


def downgrade() -> None:
    """Откат миграции."""
    bind = op.get_bind()
    columns = {column["name"] for column in sa.inspect(bind).get_columns("user_clarifications")}
    if "question_params" in columns:
        op.drop_column("user_clarifications", "question_params")
