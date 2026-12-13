"""Тесты маппера источников карточки (sources_for_card)."""

from __future__ import annotations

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
    assert xlsx_src.can_preview is False
    assert xlsx_src.extraction_routes == ["DETERMINISTIC"]
    assert len(xlsx_src.locations) == 1
    assert xlsx_src.locations[0].sheet_name == "Prices"


def test_is_previewable_document_allows_csv_and_text_formats() -> None:
    doc_csv = SimpleNamespace(
        source_format="CSV",
        detected_mime_type="text/csv",
        declared_mime_type=None,
    )
    assert _is_previewable_document(doc_csv, []) is True  # type: ignore[arg-type]
