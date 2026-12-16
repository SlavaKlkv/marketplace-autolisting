"""Unit-тесты для потокового XLSX и авто-OCR фоллбека в PdfParser."""

from __future__ import annotations

from io import BytesIO
import sys
from types import SimpleNamespace

from openpyxl import Workbook
import pytest

from app.errors import AppError
from app.parsers.limits import ParserResourceLimits
from app.parsers.pdf import PdfParser
from app.parsers.xlsx_streaming import is_xlsx_magic_bytes, parse_xlsx_streaming


def test_parse_xlsx_streaming_serializes_header_value_pairs() -> None:
    """Потоковый парсер XLSX читает read_only=True и формирует строки Header: Value."""
    wb = Workbook()
    ws = wb.active
    assert ws is not None
    ws.title = "Catalog"
    ws.append(["SKU", "Title", "Price"])
    ws.append(["A-01", "Desk Lamp", 49.5])
    buf = BytesIO()
    wb.save(buf)
    content = buf.getvalue()

    assert is_xlsx_magic_bytes(content) is True
    blocks = parse_xlsx_streaming(
        content,
        limits=ParserResourceLimits(max_file_size_bytes=10 * 1024 * 1024, max_pdf_pages=100),
        mime_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        source_name="price.xlsx",
    )
    assert len(blocks) == 1
    assert "SKU: A-01 | Title: Desk Lamp | Price: 49.5" in blocks[0].raw_content
    assert blocks[0].metadata["streaming"] == "true"


def test_parse_xlsx_streaming_rejects_invalid_magic_bytes() -> None:
    """Файл без сигнатуры PK отклоняется как INVALID_FILE."""
    with pytest.raises(AppError) as exc_info:
        parse_xlsx_streaming(
            b"not-a-zip-file",
            limits=ParserResourceLimits(max_file_size_bytes=10 * 1024 * 1024, max_pdf_pages=100),
            mime_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            source_name="fake.xlsx",
        )
    assert exc_info.value.http_status == 400


def test_pdf_parser_auto_ocr_fallback_on_empty_page(monkeypatch: pytest.MonkeyPatch) -> None:
    """PdfParser вызывает ocr_fallback для пустой/сканированной страницы PDF."""

    class FakePixmap:
        def tobytes(self, fmt: str) -> bytes:
            assert fmt == "png"
            return b"\x89PNG\r\n\x1a\nfake"

    class FakePage:
        def get_text(self, mode: str) -> str:
            return ""

        def get_pixmap(self, dpi: int) -> FakePixmap:
            assert dpi == 150
            return FakePixmap()

    class FakeDoc:
        is_encrypted = False
        page_count = 1

        def load_page(self, idx: int) -> FakePage:
            return FakePage()

        def close(self) -> None:
            pass

    monkeypatch.setitem(sys.modules, "pymupdf", SimpleNamespace(open=lambda **_: FakeDoc()))

    called_pages: list[int] = []

    def fake_ocr(png_bytes: bytes, page_num: int) -> str:
        assert png_bytes.startswith(b"\x89PNG")
        called_pages.append(page_num)
        return "Recognized SKU-999"

    parser = PdfParser(
        ParserResourceLimits(max_file_size_bytes=10 * 1024 * 1024, max_pdf_pages=100),
        ocr_fallback=fake_ocr,
        ocr_dpi=150,
    )
    blocks = parser.parse(b"%PDF-1.4", mime_type="application/pdf", source_name="scan.pdf")
    assert len(blocks) == 1
    assert called_pages == [1]
    assert blocks[0].raw_content == "Recognized SKU-999"
    assert blocks[0].metadata["extraction_route"] == "OCR_FALLBACK"
    assert blocks[0].metadata["ocr_applied"] == "true"
