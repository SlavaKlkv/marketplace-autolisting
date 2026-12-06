"""Проверка Alembic upgrade/downgrade на PostgreSQL (в Docker TEST)."""

import os
from pathlib import Path

from alembic.config import Config
import pytest
from sqlalchemy import create_engine, text

from alembic import command


def _alembic_config(sync_url: str) -> Config:
    root = Path(__file__).resolve().parents[2]
    cfg = Config(str(root / "alembic.ini"))
    cfg.set_main_option("script_location", str(root / "alembic"))
    cfg.set_main_option("sqlalchemy.url", sync_url)
    return cfg


@pytest.mark.skipif(
    os.getenv("RUN_MIGRATION_TESTS", "0") not in {"1", "true", "yes"},
    reason="Требует PostgreSQL; включается в Docker через RUN_MIGRATION_TESTS=1",
)
def test_alembic_upgrade_and_downgrade() -> None:
    """Миграция head и откат base выполняются без ошибок."""
    sync_url = os.environ["SYNC_DATABASE_URL"]
    engine = create_engine(sync_url)
    cfg = _alembic_config(sync_url)

    try:
        command.upgrade(cfg, "head")
        with engine.connect() as conn:
            tables = conn.execute(text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")).scalars().all()
        assert "processing_jobs" in tables
        assert "product_cards" in tables
        assert "outbox_events" in tables

        command.downgrade(cfg, "base")
        with engine.connect() as conn:
            tables_after = (
                conn.execute(text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")).scalars().all()
            )
        assert "processing_jobs" not in tables_after
    finally:
        engine.dispose()
