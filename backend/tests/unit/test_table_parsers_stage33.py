"""Этап 3.3: CSV/XLSX — multi-sheet, merged headers, hidden, formulas, catalog/price-list."""

from __future__ import annotations

from pathlib import Path

from app.parsers.csv_parser import CsvParser
from app.parsers.limits import ParserResourceLimits
from app.parsers.xlsx_parser import XlsxParser

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "documents" / "tables"
XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _limits() -> ParserResourceLimits:
    return ParserResourceLimits(max_file_size_bytes=5 * 1024 * 1024, max_pdf_pages=20)


def test_xlsx_multisheet_catalog_and_prices() -> None:
    """Два листа каталога/прайса получают sheet_summary и role hints."""
    content = (FIXTURES / "catalog_multisheet.xlsx").read_bytes()
    blocks = XlsxParser(_limits()).parse(content, mime_type=XLSX_MIME, source_name="catalog.xlsx")
    summaries = [b for b in blocks if b.block_type == "sheet_summary"]
    assert {s.metadata["sheet"] for s in summaries} == {"Catalog", "Prices"}
    roles = {s.metadata["sheet"]: s.metadata["sheet_role_hint"] for s in summaries}
    assert roles["Catalog"] == "catalog"
    assert roles["Prices"] == "price_list"
    assert any(b.raw_content == "Widget" for b in blocks)


def test_xlsx_merged_header_hidden_and_formula() -> None:
    """Merged header, скрытая строка/лист и формула с cached_value помечаются в metadata."""
    content = (FIXTURES / "pricelist_merged_header.xlsx").read_bytes()
    blocks = XlsxParser(_limits()).parse(content, mime_type=XLSX_MIME, source_name="offer.xlsx")

    header = next(b for b in blocks if b.raw_content == "Product Offer Header")
    assert header.metadata["merged_range"] == "A1:C1"
    assert header.metadata["is_merged_header"] == "true"

    formula = next(b for b in blocks if b.metadata.get("formula") == "=B3*5")
    # openpyxl не вычисляет формулы; cached_value появляется только если Excel сохранил кеш
    assert formula.raw_content == "=B3*5"
    assert "formula" in formula.metadata

    hidden_cell = next(b for b in blocks if b.raw_content == "HIDDEN")
    assert hidden_cell.metadata["hidden_row"] == "true"

    hidden_summary = next(
        b for b in blocks if b.block_type == "sheet_summary" and b.metadata["sheet"] == "HiddenPrices"
    )
    assert hidden_summary.metadata["hidden_sheet"] == "true"


def test_csv_catalog_and_pricelist_pair() -> None:
    """Раздельные CSV каталога и прайса сохраняют разные source_locator и role hints."""
    limits = _limits()
    catalog = CsvParser(limits).parse(
        (FIXTURES / "catalog_only.csv").read_bytes(),
        mime_type="text/csv",
        source_name="catalog_only.csv",
    )
    prices = CsvParser(limits).parse(
        (FIXTURES / "pricelist_only.csv").read_bytes(),
        mime_type="text/csv",
        source_name="pricelist_only.csv",
    )
    assert all(b.source_locator.startswith("catalog_only.csv:") for b in catalog)
    assert all(b.source_locator.startswith("pricelist_only.csv:") for b in prices)
    assert catalog[0].metadata["sheet_role_hint"] == "catalog"
    assert prices[0].metadata["sheet_role_hint"] == "price_list"
    assert prices[0].metadata["delimiter"] == ";"


def test_csv_semicolon_ragged_and_empty_rows() -> None:
    """Неровные строки и пустые строки помечаются без остановки разбора."""
    blocks = CsvParser(_limits()).parse(
        (FIXTURES / "semicolon_ragged.csv").read_bytes(),
        mime_type="text/csv",
        source_name="ragged.csv",
    )
    assert any(b.block_type == "empty_row" and b.metadata["skipped"] == "true" for b in blocks)
    assert any(b.metadata.get("ragged_row") == "true" for b in blocks if b.block_type == "cell")
    assert any(b.block_type == "header_cell" for b in blocks)
