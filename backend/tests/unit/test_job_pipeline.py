"""Пайплайн после parse: extract → structure → cards → dry-run publish."""

from __future__ import annotations

from collections.abc import Iterator
from decimal import Decimal

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.config import Settings
from app.models import (
    Base,
    DocumentBlock,
    MarketplacePublication,
    ProcessingJob,
    Product,
    ProductCard,
    SourceDocument,
)
from app.schemas.enums import ApprovalStatus, PublicationStatus, WorkflowStatus
from app.services.job_pipeline import continue_after_parse


@pytest.fixture
def session() -> Iterator[Session]:
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        poolclass=StaticPool,
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(engine, expire_on_commit=False)
    with factory() as db:
        yield db
    engine.dispose()


def test_pipeline_builds_cards_and_dry_run_publish(session: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    """CSV-подобные блоки дают карточки, экспорт мокается, публикация идёт dry-run."""
    job = ProcessingJob(
        workflow_status=WorkflowStatus.PROCESSING.value,
        max_ai_budget=Decimal("5"),
        ai_budget_currency="USD",
    )
    session.add(job)
    session.flush()
    document = SourceDocument(
        processing_job_id=job.id,
        original_filename="catalog.csv",
        content_sha256="a" * 64,
        storage_key="quarantine/x.csv",
        size_bytes=12,
        scan_status="CLEAN",
        source_metadata_raw={},
    )
    session.add(document)
    session.flush()
    cells = [
        ("header_cell", "Артикул", 0, 0, True),
        ("header_cell", "Наименование", 0, 1, True),
        ("header_cell", "Цена", 0, 2, True),
        ("header_cell", "Валюта", 0, 3, True),
        ("cell", "S1", 1, 0, False),
        ("cell", "Стул", 1, 1, False),
        ("cell", "10", 1, 2, False),
        ("cell", "USD", 1, 3, False),
    ]
    for index, (btype, value, row, col, is_header) in enumerate(cells):
        session.add(
            DocumentBlock(
                source_document_id=document.id,
                block_family="table",
                block_type=btype,
                source_locator=f"catalog.csv:row={row}:col={col}",
                reading_order=index,
                raw_content=value,
                metadata_json={
                    "row": row,
                    "col": col,
                    "is_header_row": "true" if is_header else "false",
                },
            )
        )
    session.commit()

    class _FakeExport:
        def export(self, *_a: object, **_k: object) -> list[object]:
            return []

    monkeypatch.setattr("app.services.job_pipeline.ExportService", lambda *_a, **_k: _FakeExport())
    monkeypatch.setattr("app.services.job_pipeline.load_mapping_or_error", lambda *_a, **_k: object())
    monkeypatch.setattr("app.services.job_pipeline.S3ExportStorage", lambda *_a, **_k: object())
    monkeypatch.setattr("app.services.job_pipeline.S3StorageService", lambda *_a, **_k: object())

    settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        pipeline_auto_approve=True,
        pipeline_auto_publish=True,
        pipeline_max_cards=10,
        ebay_sandbox_client_id="",
        ebay_sandbox_client_secret="",
        ebay_sandbox_refresh_token="",
    )
    result = continue_after_parse(session, settings, job_id=job.id, document_id=document.id)
    session.commit()

    assert result.cards >= 1
    assert result.publish_mode == "dry_run"
    assert result.publications >= 1
    assert session.execute(select(Product)).scalars().first() is not None
    card = session.execute(select(ProductCard).where(ProductCard.is_latest.is_(True))).scalars().first()
    assert card is not None
    assert card.approval_status == ApprovalStatus.APPROVED.value
    pub = session.execute(select(MarketplacePublication)).scalars().first()
    assert pub is not None
    assert pub.adapter_key == "dry_run"
    assert pub.publication_status == PublicationStatus.PUBLISHED.value
    session.refresh(job)
    assert job.workflow_status == WorkflowStatus.DONE.value
