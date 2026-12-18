"""Тесты основного прогона `continue_after_parse` для таблиц, пустых PDF и дублей SKU."""

from __future__ import annotations

from collections.abc import Callable

import pytest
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
from app.providers.text_router import ProviderCycleExhausted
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


def _add_text_block(session: Session, document: SourceDocument, *, block_type: str, locator: str, text: str) -> None:
    session.add(
        DocumentBlock(
            source_document_id=document.id,
            block_family="text",
            block_type=block_type,
            source_locator=locator,
            reading_order=0,
            raw_content=text,
            metadata_json={},
        )
    )


def test_pipeline_builds_product_from_labeled_text_without_model(
    session: Session,
    make_job_and_doc: Callable[..., tuple[ProcessingJob, SourceDocument]],
) -> None:
    """TXT с полями «SKU/Model/Price» становится товаром без вызова модели и без заглушки P0001."""
    job, document = make_job_and_doc("supplier_free_text_v0.3.txt", sha_char="d", size_bytes=80)
    _add_text_block(
        session,
        document,
        block_type="document",
        locator="supplier_free_text_v0.3.txt",
        text="Supplier SKU: TXT-009\nModel: TXT-A\nPrice: EUR 12.50 / pc\n",
    )
    session.commit()

    settings = Settings(_env_file=None, pipeline_max_cards=10)  # type: ignore[call-arg]
    result = continue_after_parse(session, settings, job_id=job.id, document_id=document.id)
    session.commit()

    assert result.products == 1
    product = session.execute(select(Product)).scalar_one()
    variant = session.execute(select(ProductVariant)).scalar_one()
    assert product.manufacturer_model_code == "TXT-A"
    assert variant.source_product_code == "TXT-009"
    assert variant.source_price_amount == 12.5
    assert variant.source_price_currency == "EUR"
    assert product.title_raw != "Supplier SKU: TXT-009"


def test_pipeline_docx_labeled_paragraphs_merge_into_one_product(
    session: Session,
    make_job_and_doc: Callable[..., tuple[ProcessingJob, SourceDocument]],
) -> None:
    """DOCX с подписанными абзацами даёт один товар с названием, SKU и ценой."""
    job, document = make_job_and_doc("laptop.docx", sha_char="f", size_bytes=100)
    paragraphs = [
        "Наименование: Ноутбук, серый",
        "Артикул: DEMO-LTP-001",
        "Цена: 100000 RUB",
        "Описание: Серый портативный ноутбук",
    ]
    for index, text in enumerate(paragraphs):
        session.add(
            DocumentBlock(
                source_document_id=document.id,
                block_family="text",
                block_type="paragraph",
                source_locator=f"laptop.docx:paragraph={index}",
                reading_order=index,
                raw_content=text,
                metadata_json={},
            )
        )
    session.commit()

    settings = Settings(_env_file=None, pipeline_max_cards=10)  # type: ignore[call-arg]
    result = continue_after_parse(session, settings, job_id=job.id, document_id=document.id)
    session.commit()

    assert result.products == 1
    assert result.cards == 1
    product = session.execute(select(Product)).scalar_one()
    assert product.title_raw == "Ноутбук, серый"
    assert product.source_product_code == "DEMO-LTP-001"
    assert product.source_price_amount is not None
    assert float(product.source_price_amount) == 100000.0
    assert product.source_price_currency == "RUB"


def test_pipeline_plain_paragraph_is_not_a_synthetic_product(
    session: Session,
    make_job_and_doc: Callable[..., tuple[ProcessingJob, SourceDocument]],
) -> None:
    """Абзац без полей не превращается в товар с выдуманным кодом."""
    job, document = make_job_and_doc("note.docx", sha_char="e", size_bytes=40)
    _add_text_block(
        session,
        document,
        block_type="paragraph",
        locator="note.docx:paragraph=0",
        text="Synthetic Supplier Product Sheet",
    )
    session.commit()

    settings = Settings(_env_file=None, pipeline_max_cards=10)  # type: ignore[call-arg]
    result = continue_after_parse(session, settings, job_id=job.id, document_id=document.id)
    session.commit()

    assert result.products == 0
    assert session.execute(select(Product)).scalars().first() is None


def test_pipeline_model_cycle_exhausted_does_not_finish_as_success(
    session: Session,
    make_job_and_doc: Callable[..., tuple[ProcessingJob, SourceDocument]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Если в тексте нет полей, а модели исчерпаны, файл не помечается успешным разбором."""
    job, document = make_job_and_doc("offer.txt", sha_char="9", size_bytes=40)
    _add_text_block(
        session,
        document,
        block_type="paragraph",
        locator="offer.txt:paragraph=0",
        text="Светильник промышленный, 36W, без подписей полей.",
    )
    session.commit()

    def _exhausted(*_args: object, **_kwargs: object) -> list[dict[str, str]]:
        raise ProviderCycleExhausted("Все модели завершились ошибкой в текущем цикле")

    monkeypatch.setattr("app.services.job_pipeline.runner.extract_rows_from_text_blocks", _exhausted)
    monkeypatch.setattr("app.services.job_pipeline.runner.extract_rows_via_vlm", lambda *_a, **_k: [])
    settings = Settings(_env_file=None, openrouter_text_model="test-model", pipeline_max_cards=10)  # type: ignore[call-arg]

    with pytest.raises(ProviderCycleExhausted):
        continue_after_parse(session, settings, job_id=job.id, document_id=document.id)
    assert session.execute(select(Product)).scalars().first() is None


def test_pipeline_builds_cards_from_manifest_csv_without_canonical_headers(
    session: Session,
    make_job_and_doc: Callable[..., tuple[ProcessingJob, SourceDocument]],
    add_table_cells: Callable[[SourceDocument, list[tuple[str, str, int, int, bool]], str], None],
) -> None:
    """CSV-манифест с колонками Sample ID/Catalog ID/Observed scenario даёт карточки на review.

    Раньше неизвестные заголовки оставляли все строки без SKU/title/model/price,
    группировка склеивала их в один пустой товар, и задача завершалась с 0 карточек.
    """
    job, document = make_job_and_doc("manifest.csv", sha_char="m", size_bytes=64)
    cells = [
        ("header_cell", "Sample ID", 0, 0, True),
        ("header_cell", "Catalog ID", 0, 1, True),
        ("header_cell", "Observed scenario", 0, 2, True),
        ("cell", "LLM-HO-001", 1, 0, False),
        ("cell", "QX-HW-03", 1, 1, False),
        ("cell", "electrical outlets and switches", 1, 2, False),
        ("cell", "LLM-HO-002", 2, 0, False),
        ("cell", "QX-HW-03", 2, 1, False),
        ("cell", "ventilation fans", 2, 2, False),
    ]
    add_table_cells(document, cells, "manifest.csv")
    session.commit()

    settings = Settings(_env_file=None, pipeline_max_cards=10)  # type: ignore[call-arg]
    result = continue_after_parse(session, settings, job_id=job.id, document_id=document.id)
    session.commit()

    assert result.products == 2
    assert result.cards == 2
    cards = list(session.execute(select(ProductCard).where(ProductCard.processing_job_id == job.id)).scalars())
    assert len(cards) == 2
    titles = {str(card.payload["fields"].get("title") or "") for card in cards}
    assert titles == {"electrical outlets and switches", "ventilation fans"}
    # SKU сохраняется в фактах карточки (в fields его кладёт UI-редактор, facts — источник).
    skus = {str(card.payload["facts"].get("sku") or "") for card in cards}
    assert skus == {"LLM-HO-001", "LLM-HO-002"}
    session.refresh(job)
    assert job.workflow_status == WorkflowStatus.READY_FOR_REVIEW.value
