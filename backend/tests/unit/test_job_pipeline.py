"""Пайплайн после parse: extract → structure → cards до READY_FOR_REVIEW."""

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
from app.schemas.enums import ApprovalStatus, WorkflowStatus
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


def test_pipeline_builds_pending_cards_for_review(session: Session) -> None:
    """После parse появляются карточки PENDING и статус READY_FOR_REVIEW, без publish."""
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

    settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        pipeline_max_cards=10,
    )
    result = continue_after_parse(session, settings, job_id=job.id, document_id=document.id)
    session.commit()

    assert result.cards >= 1
    assert session.execute(select(Product)).scalars().first() is not None
    card = session.execute(select(ProductCard).where(ProductCard.is_latest.is_(True))).scalars().first()
    assert card is not None
    assert card.approval_status == ApprovalStatus.PENDING.value
    assert session.execute(select(MarketplacePublication)).scalars().first() is None
    session.refresh(job)
    assert job.workflow_status == WorkflowStatus.READY_FOR_REVIEW.value


def test_pipeline_empty_pdf_pages_create_pending_cards(session: Session) -> None:
    """Сканный PDF без текста всё равно даёт карточки на review."""
    job = ProcessingJob(
        workflow_status=WorkflowStatus.PROCESSING.value,
        max_ai_budget=Decimal("5"),
        ai_budget_currency="USD",
    )
    session.add(job)
    session.flush()
    document = SourceDocument(
        processing_job_id=job.id,
        original_filename="scan.pdf",
        content_sha256="b" * 64,
        storage_key="quarantine/scan.pdf",
        size_bytes=100,
        scan_status="CLEAN",
        source_metadata_raw={},
    )
    session.add(document)
    session.flush()
    for page in (1, 2):
        session.add(
            DocumentBlock(
                source_document_id=document.id,
                block_family="page",
                block_type="pdf_page",
                source_locator=f"scan.pdf:page={page}",
                reading_order=page,
                raw_content="",
                metadata_json={"page_number": page},
            )
        )
    session.commit()

    settings = Settings(_env_file=None, pipeline_max_cards=10)  # type: ignore[call-arg]
    result = continue_after_parse(session, settings, job_id=job.id, document_id=document.id)
    session.commit()

    assert result.cards == 2
    cards = session.execute(select(ProductCard).where(ProductCard.is_latest.is_(True))).scalars().all()
    assert len(cards) == 2
    assert all(card.approval_status == ApprovalStatus.PENDING.value for card in cards)
    titles = [str((card.payload or {}).get("fields", {}).get("title") or card.payload) for card in cards]
    assert any("scan" in title.lower() or "page" in title.lower() for title in titles)
    for card in cards:
        facts = (card.payload or {}).get("facts") or {}
        fields = (card.payload or {}).get("fields") or {}
        assert facts.get("description"), "description из страницы должен попасть в facts"
        assert fields.get("description") != fields.get("title")
        assert str(facts["description"]).startswith("Source page")
    session.refresh(job)
    assert job.workflow_status == WorkflowStatus.READY_FOR_REVIEW.value


def test_facts_for_product_copies_variant_description() -> None:
    """Атрибуты варианта (в т.ч. description) попадают в confirmed facts карточки."""
    from types import SimpleNamespace

    from app.services.job_pipeline import _facts_for_product

    product = SimpleNamespace(
        title_raw="QIXIN Series — page 31",
        title_normalized=None,
        brand_name="QIXIN",
        source_product_code=None,
        gtin=None,
        source_price_amount=None,
        source_price_currency=None,
        manufacturer_model_code=None,
        attributes={},
    )
    variant = SimpleNamespace(
        title_raw="QIXIN Series — page 31",
        source_product_code="P0031",
        gtin=None,
        source_price_amount=None,
        source_price_currency=None,
        attributes={
            "description": "Source page 31 from catalog.pdf — scanned page without text layer.",
            "category": "Bathroom cabinet Series",
        },
    )
    facts = _facts_for_product(product, variant)  # type: ignore[arg-type]
    assert facts["title"] == "QIXIN Series — page 31"
    assert facts["description"].startswith("Source page 31")
    assert facts["category"] == "Bathroom cabinet Series"
    assert facts["brand"] == "QIXIN"
