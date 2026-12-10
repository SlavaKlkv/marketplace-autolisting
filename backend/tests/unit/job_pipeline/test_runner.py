"""Тесты основного прогона `continue_after_parse` для таблиц, пустых PDF и дублей SKU."""

from __future__ import annotations

from collections.abc import Callable

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.models import (
    DocumentBlock,
    MarketplacePublication,
    ProcessingJob,
    Product,
    ProductCard,
    ProductVariant,
    SourceDocument,
)
from app.schemas.enums import ApprovalStatus, WorkflowStatus
from app.services.job_pipeline import continue_after_parse
from app.services.job_progress import build_job_progress


def test_pipeline_builds_pending_cards_for_review(
    session: Session,
    make_job_and_doc: Callable[..., tuple[ProcessingJob, SourceDocument]],
    add_table_cells: Callable[[SourceDocument, list[tuple[str, str, int, int, bool]], str], None],
) -> None:
    """После parse появляются карточки PENDING и статус READY_FOR_REVIEW, без publish."""
    job, document = make_job_and_doc("catalog.csv", sha_char="a", size_bytes=12)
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
    add_table_cells(document, cells, "catalog.csv")
    session.commit()

    settings = Settings(_env_file=None, pipeline_max_cards=10)  # type: ignore[call-arg]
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


def test_pipeline_empty_pdf_pages_create_pending_cards(
    session: Session,
    make_job_and_doc: Callable[..., tuple[ProcessingJob, SourceDocument]],
) -> None:
    """Сканный PDF без текста всё равно даёт карточки на review."""
    job, document = make_job_and_doc("scan.pdf", sha_char="b", size_bytes=100)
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


def test_pipeline_finishes_terminal_when_no_cards_created(
    session: Session,
    make_job_and_doc: Callable[..., tuple[ProcessingJob, SourceDocument]],
) -> None:
    """Если карточки не созданы, задача завершается (DONE, is_terminal=True) и не висит в PROCESSING."""
    job, document = make_job_and_doc("empty.csv", sha_char="b", size_bytes=8)
    session.commit()

    settings = Settings(_env_file=None, pipeline_max_cards=10)  # type: ignore[call-arg]
    result = continue_after_parse(session, settings, job_id=job.id, document_id=document.id)
    session.refresh(job)

    assert result.cards == 0
    assert job.workflow_status == WorkflowStatus.DONE.value
    progress = build_job_progress(session, job)
    assert progress is not None
    assert progress.is_terminal is True


def test_pipeline_builds_cards_from_supplier_sku_and_model_without_title_column(
    session: Session,
    make_job_and_doc: Callable[..., tuple[ProcessingJob, SourceDocument]],
    add_table_cells: Callable[[SourceDocument, list[tuple[str, str, int, int, bool]], str], None],
) -> None:
    """Таблица с Supplier SKU и Model без колонки Title создаёт карточки с fallback-заголовком."""
    job, document = make_job_and_doc("supplier_prices.csv", sha_char="c")
    cells = [
        ("header_cell", "Supplier SKU", 0, 0, True),
        ("header_cell", "Model", 0, 1, True),
        ("header_cell", "Price", 0, 2, True),
        ("header_cell", "Currency", 0, 3, True),
        ("cell", "TEST-VNT-800-OAK", 1, 0, False),
        ("cell", "VNT-800", 1, 1, False),
        ("cell", "329", 1, 2, False),
        ("cell", "USD", 1, 3, False),
    ]
    add_table_cells(document, cells, "supplier_prices.csv")
    session.commit()

    settings = Settings(_env_file=None, pipeline_max_cards=10)  # type: ignore[call-arg]
    result = continue_after_parse(session, settings, job_id=job.id, document_id=document.id)
    session.refresh(job)

    assert result.cards == 1
    assert job.workflow_status == WorkflowStatus.READY_FOR_REVIEW.value
    card = session.execute(select(ProductCard).where(ProductCard.processing_job_id == job.id)).scalar_one()
    assert card.payload["facts"]["title"] == "VNT-800"
    assert card.payload["facts"]["sku"] == "TEST-VNT-800-OAK"


def test_pipeline_deduplicates_duplicate_variant_sku_rows(
    session: Session,
    make_job_and_doc: Callable[..., tuple[ProcessingJob, SourceDocument]],
    add_table_cells: Callable[[SourceDocument, list[tuple[str, str, int, int, bool]], str], None],
) -> None:
    """Дубли строк с одинаковым (product_id, source_product_code) не вызывают UniqueViolation."""
    job, document = make_job_and_doc("dup_sku.csv", sha_char="f")
    cells = [
        ("header_cell", "Supplier SKU", 0, 0, True),
        ("header_cell", "Model", 0, 1, True),
        ("header_cell", "Price", 0, 2, True),
        ("header_cell", "Currency", 0, 3, True),
        ("header_cell", "Notes", 0, 4, True),
        ("cell", "TBL-410", 1, 0, False),
        ("cell", "TBL-410", 1, 1, False),
        ("cell", "180", 1, 2, False),
        ("cell", "USD", 1, 3, False),
        ("cell", "First", 1, 4, False),
        ("cell", "TBL-410", 2, 0, False),
        ("cell", "TBL-410", 2, 1, False),
        ("cell", "195", 2, 2, False),
        ("cell", "USD", 2, 3, False),
        ("cell", "Second", 2, 4, False),
    ]
    add_table_cells(document, cells, "dup_sku.csv")
    session.commit()

    settings = Settings(_env_file=None, pipeline_max_cards=10)  # type: ignore[call-arg]
    result = continue_after_parse(session, settings, job_id=job.id, document_id=document.id)
    session.commit()
    session.refresh(job)

    assert result.variants == 1
    assert result.cards == 1
    assert job.workflow_status == WorkflowStatus.READY_FOR_REVIEW.value
    variants = list(session.execute(select(ProductVariant)).scalars())
    assert len(variants) == 1
    assert variants[0].source_product_code == "TBL-410"
