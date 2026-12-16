"""Тесты маппера источников карточки (sources_for_card)."""

from __future__ import annotations

import io
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

from app.api.v1.cards.mappers import _basename_only, _is_previewable_document, _parse_location, sources_for_card


def test_basename_only_strips_posix_and_windows_paths() -> None:
    assert _basename_only("/var/uploads/2026/catalog.pdf") == "catalog.pdf"
    assert _basename_only(r"C:\Users\Admin\Desktop\price_list.xlsx") == "price_list.xlsx"
    assert _basename_only("plain.png") == "plain.png"


def test_parse_location_extracts_page_and_sheet() -> None:
    assert _parse_location("page=14") == (14, None)
    assert _parse_location("slide:3") == (3, None)
    assert _parse_location("sheet=PriceList!row=22") == (None, "PriceList")


def test_sources_for_card_returns_multiple_files_locations_and_routes() -> None:
    job_id = uuid4()
    product_id = uuid4()
    card_id = uuid4()
    doc_pdf_id = uuid4()
    doc_xlsx_id = uuid4()

    doc_pdf = SimpleNamespace(
        id=doc_pdf_id,
        processing_job_id=job_id,
        original_filename="/nested/dir/qixin_catalog.pdf",
        source_format="PDF",
        detected_mime_type="application/pdf",
        declared_mime_type=None,
    )
    doc_xlsx = SimpleNamespace(
        id=doc_xlsx_id,
        processing_job_id=job_id,
        original_filename=r"C:\prices\price_2026.xlsx",
        source_format="XLSX",
        detected_mime_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        declared_mime_type=None,
    )
    pages = [
        SimpleNamespace(source_document_id=doc_pdf_id, page_number=1, rendered_storage_key="renders/p1.png"),
        SimpleNamespace(source_document_id=doc_pdf_id, page_number=4, rendered_storage_key="renders/p4.png"),
    ]
    evidences = [
        SimpleNamespace(
            source_document_id=doc_pdf_id,
            linked_entity_id=product_id,
            source_locator="page=4",
            extraction_route="LLM",
        ),
        SimpleNamespace(
            source_document_id=doc_xlsx_id,
            linked_entity_id=product_id,
            source_locator="sheet=Prices!row=10",
            extraction_route="DETERMINISTIC",
        ),
    ]
    card = SimpleNamespace(
        card_id=card_id,
        processing_job_id=job_id,
        product_id=product_id,
        variant_id=None,
    )

    session = MagicMock()
    session.execute.side_effect = [
        MagicMock(scalars=MagicMock(return_value=[doc_pdf, doc_xlsx])),
        MagicMock(scalars=MagicMock(return_value=pages)),
        MagicMock(scalars=MagicMock(return_value=evidences)),
    ]

    sources = sources_for_card(session, card)  # type: ignore[arg-type]
    assert len(sources) == 2

    pdf_src = next(item for item in sources if item.document_id == doc_pdf_id)
    assert pdf_src.filename == "qixin_catalog.pdf"
    assert pdf_src.can_preview is True
    assert pdf_src.extraction_routes == ["LLM"]
    assert len(pdf_src.locations) == 1
    assert pdf_src.locations[0].page_number == 4
    assert pdf_src.locations[0].preview_url == f"/api/v1/cards/{card_id}/sources/{doc_pdf_id}/preview?page=4"

    xlsx_src = next(item for item in sources if item.document_id == doc_xlsx_id)
    assert xlsx_src.filename == "price_2026.xlsx"
    assert xlsx_src.can_preview is True
    assert xlsx_src.extraction_routes == ["DETERMINISTIC"]
    assert len(xlsx_src.locations) == 1
    assert xlsx_src.locations[0].sheet_name == "Prices"


def test_sources_for_card_does_not_include_other_products_sources() -> None:
    job_id = uuid4()
    product_id = uuid4()
    other_product_id = uuid4()
    card_id = uuid4()
    own_doc_id = uuid4()
    foreign_doc_id = uuid4()

    own_doc = SimpleNamespace(
        id=own_doc_id,
        processing_job_id=job_id,
        original_filename="own.pdf",
        source_format="PDF",
        detected_mime_type="application/pdf",
        declared_mime_type=None,
    )
    foreign_doc = SimpleNamespace(
        id=foreign_doc_id,
        processing_job_id=job_id,
        original_filename="foreign.pdf",
        source_format="PDF",
        detected_mime_type="application/pdf",
        declared_mime_type=None,
    )
    own_evidence = SimpleNamespace(
        source_document_id=own_doc_id,
        linked_entity_id=product_id,
        source_locator="page=2",
        extraction_route="DETERMINISTIC",
    )
    SimpleNamespace(
        source_document_id=foreign_doc_id,
        linked_entity_id=other_product_id,
        source_locator="page=5",
        extraction_route="DETERMINISTIC",
    )
    card = SimpleNamespace(
        card_id=card_id,
        processing_job_id=job_id,
        product_id=product_id,
        variant_id=None,
    )

    session = MagicMock()
    session.execute.side_effect = [
        MagicMock(scalars=MagicMock(return_value=[own_doc, foreign_doc])),
        MagicMock(scalars=MagicMock(return_value=[])),
        MagicMock(scalars=MagicMock(return_value=[own_evidence])),
    ]

    sources = sources_for_card(session, card)  # type: ignore[arg-type]
    assert [item.document_id for item in sources] == [own_doc_id]


def test_sources_for_card_without_linked_evidence_does_not_mix_job_docs() -> None:
    job_id = uuid4()
    product_id = uuid4()
    card_id = uuid4()
    doc_one_id = uuid4()
    doc_two_id = uuid4()
    doc_one = SimpleNamespace(
        id=doc_one_id,
        processing_job_id=job_id,
        original_filename="catalog.pdf",
        source_format="PDF",
        detected_mime_type="application/pdf",
        declared_mime_type=None,
    )
    doc_two = SimpleNamespace(
        id=doc_two_id,
        processing_job_id=job_id,
        original_filename="prices.xlsx",
        source_format="XLSX",
        detected_mime_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        declared_mime_type=None,
    )
    card = SimpleNamespace(
        card_id=card_id,
        processing_job_id=job_id,
        product_id=product_id,
        variant_id=None,
        payload={},
        source_metadata_raw={},
    )

    session = MagicMock()
    session.execute.side_effect = [
        MagicMock(scalars=MagicMock(return_value=[doc_one, doc_two])),
        MagicMock(scalars=MagicMock(return_value=[])),
        MagicMock(scalars=MagicMock(return_value=[])),
        MagicMock(scalars=MagicMock(return_value=[])),
    ]

    assert sources_for_card(session, card) == []  # type: ignore[arg-type]


def test_sources_for_card_fallback_assigns_docs_by_card_values() -> None:
    """Без linked_entity_id документы распределяются по карточкам по значениям полей."""
    job_id = uuid4()
    product_id = uuid4()
    card_id = uuid4()
    doc_pdf_id = uuid4()
    doc_docx_id = uuid4()
    doc_pdf = SimpleNamespace(
        id=doc_pdf_id,
        processing_job_id=job_id,
        original_filename="standing_desk.pdf",
        source_format="PDF",
        detected_mime_type="application/pdf",
        declared_mime_type=None,
    )
    doc_docx = SimpleNamespace(
        id=doc_docx_id,
        processing_job_id=job_id,
        original_filename="shoes.docx",
        source_format="DOCX",
        detected_mime_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        declared_mime_type=None,
    )
    evidence_desk = SimpleNamespace(
        source_document_id=doc_pdf_id,
        linked_entity_id=None,
        source_locator="standing_desk.pdf:page=1",
        extraction_route="DETERMINISTIC",
        target_field="title",
        raw_value="Регулируемый стол",
        normalized_candidate="Регулируемый стол",
    )
    evidence_shoes = SimpleNamespace(
        source_document_id=doc_docx_id,
        linked_entity_id=None,
        source_locator="shoes.docx:paragraph=0",
        extraction_route="DETERMINISTIC",
        target_field="source_product_code",
        raw_value="DEMO-SNK-001",
        normalized_candidate="DEMO-SNK-001",
    )
    card = SimpleNamespace(
        card_id=card_id,
        processing_job_id=job_id,
        product_id=product_id,
        variant_id=None,
        payload={
            "facts": {"title": "Регулируемый стол", "price": "30000.000000"},
            "fields": {"title": "Регулируемый стол с чёрной столешницей"},
        },
        source_metadata_raw={},
    )

    session = MagicMock()
    session.execute.side_effect = [
        MagicMock(scalars=MagicMock(return_value=[doc_pdf, doc_docx])),
        MagicMock(scalars=MagicMock(return_value=[])),
        MagicMock(scalars=MagicMock(return_value=[])),
        MagicMock(scalars=MagicMock(return_value=[evidence_desk, evidence_shoes])),
    ]

    sources = sources_for_card(session, card)  # type: ignore[arg-type]
    assert [item.document_id for item in sources] == [doc_pdf_id]
    assert sources[0].filename == "standing_desk.pdf"
    assert sources[0].extraction_routes == ["DETERMINISTIC"]


def test_is_previewable_document_allows_csv_and_text_formats() -> None:
    doc_csv = SimpleNamespace(
        source_format="CSV",
        detected_mime_type="text/csv",
        declared_mime_type=None,
    )
    assert _is_previewable_document(doc_csv, []) is True  # type: ignore[arg-type]


def test_build_source_preview_data_for_csv_and_text() -> None:
    from app.api.v1.cards.source_preview import build_source_preview_data

    csv_bytes = b"sku,price,name\nA-1,100,Item 1\nA-2,200,Item 2\n"
    csv_preview = build_source_preview_data(
        csv_bytes,
        filename="prices.csv",
        source_format="CSV",
        mime_type="text/csv",
        media_url="/api/v1/cards/c1/sources/d1/preview",
        download_url="/api/v1/cards/c1/sources/d1/preview?download=true",
        highlight_row=3,
    )
    assert csv_preview.kind == "table"
    assert csv_preview.headers == ["sku", "price", "name"]
    assert len(csv_preview.rows) == 2
    assert csv_preview.rows[1].row_number == 3
    assert csv_preview.highlight_row == 3

    txt_preview = build_source_preview_data(
        b"Line 1\nLine 2\n",
        filename="notes.txt",
        source_format="TXT",
        mime_type="text/plain",
        media_url="/api/v1/cards/c1/sources/d2/preview",
        download_url="/api/v1/cards/c1/sources/d2/preview?download=true",
    )
    assert txt_preview.kind == "text"
    assert txt_preview.lines == ["Line 1", "Line 2"]


def _make_docx_with_image_bytes() -> bytes:
    """Собирает минимальный DOCX: абзац текста и одна PNG-картинка."""
    import base64
    import io

    from docx import Document
    from docx.shared import Inches

    png = base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
    )
    doc = Document()
    doc.add_paragraph("Артикул: T-001")
    doc.add_paragraph("200 USD")
    doc.add_picture(io.BytesIO(png), width=Inches(1))
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def test_build_source_preview_data_for_docx_exposes_images_and_blocks() -> None:
    from app.api.v1.cards.source_preview import build_source_preview_data, extract_document_image

    data = _make_docx_with_image_bytes()
    preview = build_source_preview_data(
        data,
        filename="shoes.docx",
        source_format="DOCX",
        mime_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        media_url="/api/v1/cards/c1/sources/d1/preview",
        images_base_url="/api/v1/cards/c1/sources/d1",
        download_url="/api/v1/cards/c1/sources/d1/preview?download=true",
    )
    assert preview.kind == "document"
    assert preview.images == ["/api/v1/cards/c1/sources/d1/images/0"]
    section = preview.sections[0]
    assert any(block.kind == "image" for block in section.blocks)
    image_blocks = [block for block in section.blocks if block.kind == "image"]
    assert image_blocks[0].image_index == 0
    assert section.paragraphs == ["Артикул: T-001", "200 USD"]

    from docx import Document

    extracted = extract_document_image(Document(io.BytesIO(data)), 0)
    assert extracted is not None
    blob, mime = extracted
    assert mime == "image/png"
    assert blob.startswith(b"\x89PNG")


def test_extract_document_image_returns_none_for_missing_index() -> None:
    import io

    from docx import Document

    from app.api.v1.cards.source_preview import extract_document_image

    data = _make_docx_with_image_bytes()
    doc = Document(io.BytesIO(data))
    assert extract_document_image(doc, 5) is None
