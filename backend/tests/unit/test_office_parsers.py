"""Тесты PDF/DOCX/PPTX/XLSX парсеров на минимальных фикстурах."""

from __future__ import annotations

from io import BytesIO
from types import SimpleNamespace

import pytest

from app.parsers.docx_parser import DocxParser
from app.parsers.limits import ParserResourceLimits
from app.parsers.pdf import PdfParser
from app.parsers.pptx_parser import PptxParser
from app.parsers.xlsx_parser import XlsxParser


def _limits() -> ParserResourceLimits:
    return ParserResourceLimits(max_file_size_bytes=5 * 1024 * 1024, max_pdf_pages=20)


def test_pdf_parser_extracts_text(monkeypatch: pytest.MonkeyPatch) -> None:
    """PDF-парсер извлекает текст через mock PyMuPDF (без native crash на Darwin)."""

    class _Page:
        def get_text(self, _mode: str) -> str:
            return "Hello PDF"

    class _Doc:
        is_encrypted = False
        page_count = 1

        def load_page(self, _index: int) -> _Page:
            return _Page()

        def close(self) -> None:
            return None

    monkeypatch.setitem(__import__("sys").modules, "pymupdf", SimpleNamespace(open=lambda **_k: _Doc()))
    blocks = PdfParser(_limits()).parse(b"%PDF-mock", mime_type="application/pdf", source_name="a.pdf")
    assert any("Hello PDF" in block.raw_content for block in blocks)


def test_docx_parser_paragraph() -> None:
    """DOCX возвращает абзац с локатором."""
    from docx import Document

    document = Document()
    document.add_paragraph("Hello DOCX")
    buffer = BytesIO()
    document.save(buffer)
    blocks = DocxParser(_limits()).parse(
        buffer.getvalue(),
        mime_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        source_name="a.docx",
    )
    assert any(block.raw_content == "Hello DOCX" for block in blocks)


def test_pptx_parser_shape_text() -> None:
    """PPTX извлекает текст фигуры."""
    from pptx import Presentation
    from pptx.util import Inches

    presentation = Presentation()
    slide = presentation.slides.add_slide(presentation.slide_layouts[5])
    box = slide.shapes.add_textbox(Inches(1), Inches(1), Inches(3), Inches(1))
    box.text_frame.text = "Hello PPTX"
    buffer = BytesIO()
    presentation.save(buffer)
    blocks = PptxParser(_limits()).parse(
        buffer.getvalue(),
        mime_type="application/vnd.openxmlformats-officedocument.presentationml.presentation",
        source_name="a.pptx",
    )
    assert any(block.raw_content == "Hello PPTX" for block in blocks)


def test_xlsx_parser_cell() -> None:
    """XLSX сохраняет locator sheet/cell."""
    from openpyxl import Workbook

    workbook = Workbook()
    sheet = workbook.active
    assert sheet is not None
    sheet.title = "Prices"
    sheet["A1"] = "SKU"
    sheet["B1"] = 10
    buffer = BytesIO()
    workbook.save(buffer)
    blocks = XlsxParser(_limits()).parse(
        buffer.getvalue(),
        mime_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        source_name="a.xlsx",
    )
    assert any(block.raw_content == "SKU" and "sheet=Prices" in block.source_locator for block in blocks)
