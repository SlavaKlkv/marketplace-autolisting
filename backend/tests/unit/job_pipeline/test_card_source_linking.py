"""Тесты привязки FieldEvidence к товарам и распределения источников по карточкам."""

from __future__ import annotations

from collections.abc import Callable
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import DocumentBlock, FieldEvidence, ProcessingJob, Product, ProductCard, SourceDocument
from app.schemas.enums import ProductEntityRole
from app.services.job_pipeline.card_source_linking import (
    _group_key,
    _page_number,
    _row_index,
    link_evidence_to_products,
)


def test_locator_parsers() -> None:
    assert _row_index("catalog.xlsx:sheet=Products:cell=B3") == 3
    assert _row_index("catalog.pdf:page=1") is None
    assert _page_number("catalog.pdf:page=4") == 4
    assert _page_number("deck.pptx:slide=2:shape=1") == 2
    assert _group_key("doc.docx:paragraph=3") == "paragraph:doc.docx"
    assert _group_key("deck.pptx:slide=2:shape=1") == "slide:deck.pptx:2"
    assert _group_key("catalog.pdf:page=1") is None


def _product(
    job: ProcessingJob,
    *,
    title: str,
    rows: list[int] | None = None,
    sku: str | None = None,
    meta: dict | None = None,
) -> Product:
    metadata = {"row_indexes": rows or []}
    if meta:
        metadata.update(meta)
    return Product(
        processing_job_id=job.id,
        entity_role=ProductEntityRole.STANDALONE_SELLABLE.value,
        title_raw=title,
        source_product_code=sku,
        source_price_amount=Decimal("10"),
        source_price_currency="USD",
        attributes={},
        source_metadata_raw=metadata,
    )


def test_link_evidence_by_row_indexes(
    session: Session, make_job_and_doc: Callable[..., tuple[ProcessingJob, SourceDocument]]
) -> None:
    """Evidence из строк таблицы привязывается к товару с тем же row_index."""
    job, document = make_job_and_doc("price.xlsx", sha_char="a")
    desk = _product(job, title="Регулируемый стол", rows=[1])
    shoes = _product(job, title="Кроссовки", rows=[2], sku="SNK-001")
    session.add_all([desk, shoes])
    session.flush()
    desk_title = FieldEvidence(
        processing_job_id=job.id,
        source_document_id=document.id,
        target_field="title",
        source_type="SOURCE_DOCUMENT",
        raw_value="Регулируемый стол",
        normalized_candidate="Регулируемый стол",
        source_locator="price.xlsx:sheet=Products:row=1:col=1",
    )
    shoes_sku = FieldEvidence(
        processing_job_id=job.id,
        source_document_id=document.id,
        target_field="source_product_code",
        source_type="SOURCE_DOCUMENT",
        raw_value="SNK-001",
        normalized_candidate="SNK-001",
        source_locator="price.xlsx:sheet=Products:row=2:col=0",
    )
    session.add_all([desk_title, shoes_sku])
    session.flush()

    linked = link_evidence_to_products(session, job_id=job.id)

    assert linked == 2
    assert desk_title.linked_entity_id == desk.id
    assert shoes_sku.linked_entity_id == shoes.id
    assert desk_title.linked_entity_type == "product"


def test_link_evidence_by_title_when_row_indexes_missing(
    session: Session, make_job_and_doc: Callable[..., tuple[ProcessingJob, SourceDocument]]
) -> None:
    """Без row_indexes строка товара находится по совпадению title-evidence."""
    job, document = make_job_and_doc("vlm.pdf", sha_char="b")
    desk = _product(job, title="Регулируемый стол")
    session.add(desk)
    session.flush()
    evidence = FieldEvidence(
        processing_job_id=job.id,
        source_document_id=document.id,
        target_field="title",
        source_type="SOURCE_DOCUMENT",
        raw_value="регулируемый  стол",
        normalized_candidate="Регулируемый стол",
        source_locator="vlm.pdf:page=2:row=4:col=1",
    )
    session.add(evidence)
    session.flush()

    assert link_evidence_to_products(session, job_id=job.id) == 1
    assert evidence.linked_entity_id == desk.id


def test_link_evidence_by_docx_paragraph_group(
    session: Session, make_job_and_doc: Callable[..., tuple[ProcessingJob, SourceDocument]]
) -> None:
    """Абзацы DOCX привязываются к товару своей группы (файла)."""
    job, document = make_job_and_doc("laptop.docx", sha_char="c")
    laptop = _product(job, title="Ноутбук", meta={"source_locator": "laptop.docx:paragraph=0"})
    session.add(laptop)
    session.flush()
    paragraph_evidence = FieldEvidence(
        processing_job_id=job.id,
        source_document_id=document.id,
        target_field="price",
        source_type="SOURCE_DOCUMENT",
        raw_value="100000 RUB",
        normalized_candidate="100000",
        source_locator="laptop.docx:paragraph=2",
    )
    session.add(paragraph_evidence)
    session.flush()

    assert link_evidence_to_products(session, job_id=job.id) == 1
    assert paragraph_evidence.linked_entity_id == laptop.id


def test_link_evidence_by_page_for_single_product(
    session: Session, make_job_and_doc: Callable[..., tuple[ProcessingJob, SourceDocument]]
) -> None:
    """Один товар — page-evidence единственного документа привязывается к нему."""
    job, document = make_job_and_doc("desk.pdf", sha_char="d")
    desk = _product(job, title="Стол")
    session.add(desk)
    session.flush()
    page_evidence = FieldEvidence(
        processing_job_id=job.id,
        source_document_id=document.id,
        target_field="title",
        source_type="SOURCE_DOCUMENT",
        raw_value="Стол",
        normalized_candidate="Стол",
        source_locator="desk.pdf:page=1",
    )
    session.add(page_evidence)
    session.flush()

    assert link_evidence_to_products(session, job_id=job.id) == 1
    assert page_evidence.linked_entity_id == desk.id


def test_link_evidence_ambiguous_row_resolves_by_value(
    session: Session, make_job_and_doc: Callable[..., tuple[ProcessingJob, SourceDocument]]
) -> None:
    """Неоднозначная строка не даёт владельца по row, но evidence привязывается по значению title."""
    job, document = make_job_and_doc("dup.xlsx", sha_char="e")
    first = _product(job, title="Первый", rows=[0])
    second = _product(job, title="Второй", rows=[0])
    session.add_all([first, second])
    session.flush()
    evidence = FieldEvidence(
        processing_job_id=job.id,
        source_document_id=document.id,
        target_field="title",
        source_type="SOURCE_DOCUMENT",
        raw_value="Первый",
        normalized_candidate="Первый",
        source_locator="dup.xlsx:sheet=Products:row=0:col=1",
    )
    session.add(evidence)
    session.flush()

    assert link_evidence_to_products(session, job_id=job.id) == 1
    assert evidence.linked_entity_id == first.id


def test_link_evidence_ambiguous_value_stays_unlinked(
    session: Session, make_job_and_doc: Callable[..., tuple[ProcessingJob, SourceDocument]]
) -> None:
    """Если значение совпадает с несколькими товарами — evidence остаётся без владельца."""
    job, document = make_job_and_doc("dup.xlsx", sha_char="f")
    first = _product(job, title="Один", rows=[0])
    second = _product(job, title="Два", rows=[1])
    duplicate = _product(job, title="Один", rows=[2])
    session.add_all([first, second, duplicate])
    session.flush()
    evidence = FieldEvidence(
        processing_job_id=job.id,
        source_document_id=document.id,
        target_field="title",
        source_type="SOURCE_DOCUMENT",
        raw_value="Один",
        normalized_candidate="Один",
        source_locator="dup.xlsx:sheet=Products:row=9:col=1",
    )
    session.add(evidence)
    session.flush()

    assert link_evidence_to_products(session, job_id=job.id) == 0
    assert evidence.linked_entity_id is None


def test_pipeline_two_documents_assigns_sources_to_own_cards(
    session: Session,
    make_job_and_doc: Callable[..., tuple[ProcessingJob, SourceDocument]],
    add_table_cells: Callable[[SourceDocument, list[tuple[str, str, int, int, bool]], str], None],
) -> None:
    """Два документа задачи: каждая карточка видит только источник своего товара."""
    from app.config import Settings
    from app.services.job_pipeline import continue_after_parse

    job, desk_doc = make_job_and_doc("standing_desk.pdf", sha_char="1", mime_type="application/pdf")
    desk_doc.source_format = "PDF"
    session.add(
        DocumentBlock(
            source_document_id=desk_doc.id,
            block_family="page",
            block_type="pdf_page",
            source_locator="standing_desk.pdf:page=1",
            reading_order=0,
            raw_content="Название: Регулируемый стол\nЦена: 30000 RUB\nЦвет: чёрный",
            metadata_json={"page_number": 1},
        )
    )
    shoes = SourceDocument(
        processing_job_id=job.id,
        original_filename="shoes.docx",
        detected_mime_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        source_format="DOCX",
        content_sha256="2" * 64,
        storage_key="quarantine/shoes.docx",
        size_bytes=20,
        scan_status="CLEAN",
        source_metadata_raw={},
    )
    session.add(shoes)
    session.flush()
    session.add_all(
        [
            DocumentBlock(
                source_document_id=shoes.id,
                block_family="text",
                block_type="paragraph",
                source_locator="shoes.docx:paragraph=0",
                reading_order=0,
                raw_content="Артикул: SNK-001",
                metadata_json={},
            ),
            DocumentBlock(
                source_document_id=shoes.id,
                block_family="text",
                block_type="paragraph",
                source_locator="shoes.docx:paragraph=1",
                reading_order=1,
                raw_content="200 USD",
                metadata_json={},
            ),
        ]
    )
    session.commit()

    settings = Settings(_env_file=None, pipeline_max_cards=10)  # type: ignore[call-arg]
    continue_after_parse(session, settings, job_id=job.id, document_id=desk_doc.id)
    continue_after_parse(session, settings, job_id=job.id, document_id=shoes.id)
    session.commit()

    from app.api.v1.cards.mappers import sources_for_card

    cards = list(
        session.execute(
            select(ProductCard).where(ProductCard.processing_job_id == job.id, ProductCard.is_latest)
        ).scalars()
    )
    assert len(cards) == 2
    by_filename: dict[str, list[str]] = {}
    for card in cards:
        card_sources = sources_for_card(session, card)
        by_filename[card.payload["facts"]["title"]] = [source.filename for source in card_sources]
    assert sorted(by_filename["Регулируемый стол"]) == ["standing_desk.pdf"]
    assert sorted(by_filename[next(k for k in by_filename if k != "Регулируемый стол")]) == ["shoes.docx"]
