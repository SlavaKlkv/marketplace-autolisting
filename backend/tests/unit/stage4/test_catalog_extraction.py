"""Тесты CatalogExtractionAgent на блоках реальных парсеров и синтетических dict."""

from io import BytesIO
from uuid import uuid4

from openpyxl import Workbook

from app.agents.catalog_extraction import CatalogExtractionAgent
from app.parsers.csv_parser import CsvParser
from app.parsers.limits import ParserResourceLimits
from app.parsers.registry import ParsedBlock
from app.parsers.xlsx_parser import XlsxParser
from app.schemas.enums import AssociationStatus, EvidenceSourceType, ExtractionRoute

LIMITS = ParserResourceLimits(max_file_size_bytes=10_000_000, max_pdf_pages=10)
XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
GTIN = "4006381333931"
JOB = uuid4()


def _csv_blocks() -> list[ParsedBlock]:
    content = (
        f'Артикул,Наименование,GTIN,Цена,Валюта,Цвет\nS1,Стул  офисный,{GTIN},"1 200,50",руб.,чёрный\n'
        "S2,Стол,123,abc,???,\n,,,,,\n"
    )
    return CsvParser(LIMITS).parse(content.encode(), mime_type="text/csv", source_name="catalog.csv")


def test_csv_blocks_to_evidence() -> None:
    result = CatalogExtractionAgent().run(JOB, _csv_blocks())
    by_field = {(e.target_field, e.raw_value): e for e in result.evidence}
    gtin = by_field[("gtin", GTIN)]
    assert gtin.association_status == AssociationStatus.UNLINKED
    assert gtin.source_type == EvidenceSourceType.SOURCE_DOCUMENT
    assert gtin.extraction_route == ExtractionRoute.DETERMINISTIC
    assert by_field[("price", "1 200,50")].normalized_candidate == "1200.50"
    assert by_field[("currency", "руб.")].normalized_candidate == "RUB"
    assert by_field[("title", "Стул  офисный")].normalized_candidate == "Стул офисный"
    assert result.evidence_locators[str(gtin.id)] == "catalog.csv:row=1:col=2"
    # «Цвет» не входит в известные поля → не evidence; невалидные значения → issues
    assert not any(e.target_field == "Цвет" for e in result.evidence)
    invalid = {(i["field"], i["raw"]) for i in result.issues if i["type"] == "INVALID_VALUE"}
    assert invalid == {("gtin", "123"), ("price", "abc"), ("currency", "???")}


def test_extract_rows_keeps_unknown_columns_for_structuring() -> None:
    extraction, issues = CatalogExtractionAgent().extract_rows(_csv_blocks())
    assert issues == []
    assert extraction.rows[0] == {
        "source_product_code": "S1",
        "title": "Стул  офисный",
        "gtin": GTIN,
        "price": "1 200,50",
        "currency": "руб.",
        "Цвет": "чёрный",
    }
    assert extraction.locators[0]["Цвет"] == "catalog.csv:row=1:col=5"
    assert len(extraction.rows) == 2


def test_header_mapping_overrides_synonyms() -> None:
    blocks = CsvParser(LIMITS).parse(b"Foo,Bar\nX1,10\n", mime_type="text/csv", source_name="c.csv")
    agent = CatalogExtractionAgent()
    assert agent.map_header("Foo") is None
    result = agent.run(JOB, blocks, header_mapping={"foo": "source_product_code", "bar": "price"})
    assert {(e.target_field, e.normalized_candidate) for e in result.evidence} == {
        ("source_product_code", "X1"),
        ("price", "10"),
    }


def _xlsx_blocks() -> list[ParsedBlock]:
    workbook = Workbook()
    sheet = workbook.active
    assert sheet is not None
    sheet.title = "Каталог"
    sheet.append(["SKU", "Name", "Price", "Currency"])
    sheet.append(["A1", "Лампа", 15.5, "USD"])
    sheet.append(["A2", "Свеча", "=B2&C2", "USD"])
    sheet.append(["A3", "Рамка", 5, "USD"])
    sheet.row_dimensions[4].hidden = True
    buffer = BytesIO()
    workbook.save(buffer)
    return XlsxParser(LIMITS).parse(buffer.getvalue(), mime_type=XLSX_MIME, source_name="o.xlsx")


def test_xlsx_formula_without_cache_and_hidden_rows_flagged() -> None:
    result = CatalogExtractionAgent().run(JOB, _xlsx_blocks())
    issue_types = {i["type"] for i in result.issues}
    assert "FORMULA_WITHOUT_CACHED_VALUE" in issue_types and "HIDDEN_ROW" in issue_types
    prices = [e.normalized_candidate for e in result.evidence if e.target_field == "price"]
    assert prices == ["15.5", "5"]
    assert {e.normalized_candidate for e in result.evidence if e.target_field == "source_product_code"} == {
        "A1",
        "A2",
        "A3",
    }


def test_formula_with_cached_value_is_used() -> None:
    header = {
        "block_family": "table",
        "block_type": "cell",
        "source_locator": "t.xlsx:sheet=S:cell=A1",
        "raw_content": "Price",
        "metadata": {"coordinate": "A1"},
    }
    cell = {
        "block_family": "table",
        "block_type": "cell",
        "source_locator": "t.xlsx:sheet=S:cell=A2",
        "raw_content": "=1+1",
        "metadata": {"coordinate": "A2", "formula": "=1+1", "cached_value": "2"},
    }
    extraction, issues = CatalogExtractionAgent().extract_rows([header, cell])
    assert extraction.rows == [{"price": "2"}] and issues == []


def test_sheet_error_and_empty_rows_and_foreign_blocks() -> None:
    blocks = [
        {"block_type": "sheet_error", "source_locator": "f:sheet=S", "metadata": {"error": "bad"}},
        {"block_type": "empty_row", "source_locator": "f:row=3", "metadata": {"row": "3", "col": "0"}},
        {"block_type": "document", "block_family": "text", "source_locator": "f", "raw_content": "", "metadata": {}},
        {
            "block_type": "cell",
            "source_locator": "f:row=1:col=0",
            "raw_content": "x",
            "metadata": {"row": "1", "col": "0"},
        },
        {
            "block_type": "cell",
            "source_locator": "f:row=2:col=5",
            "raw_content": "v",
            "metadata": {"row": "2", "col": "5"},
        },
        {
            "block_type": "cell",
            "source_locator": "f:row=2:col=0",
            "raw_content": "  ",
            "metadata": {"row": "2", "col": "0"},
        },
    ]
    extraction, issues = CatalogExtractionAgent().extract_rows(blocks)
    assert issues[0]["type"] == "SHEET_ERROR"
    assert extraction.rows == []


def test_text_blocks_extract_labelled_values() -> None:
    block = ParsedBlock(
        block_family="text",
        block_type="document",
        source_locator="t.txt:chars:0-80",
        raw_content=(
            f"Каталог\nАртикул: AB-1\nGTIN: {GTIN}\nЦена: 1 990 ₽\nПримечание: не поле\nмусор без разделителя\n"
        ),
        metadata={},
    )
    result = CatalogExtractionAgent().run(JOB, [block])
    got = {(e.target_field, e.normalized_candidate) for e in result.evidence}
    assert got == {("source_product_code", "AB-1"), ("gtin", GTIN), ("price", "1990")}
    assert all(loc == "t.txt:chars:0-80" for loc in result.evidence_locators.values())


def test_repeated_header_row_is_skipped() -> None:
    """Строка, где в ячейках снова написаны названия колонок, не становится INVALID_VALUE."""
    workbook = Workbook()
    sheet = workbook.active
    assert sheet is not None
    sheet.title = "Price List"
    sheet.append(["SKU", "Name", "Price", "Currency"])
    sheet.append(["sku", "name", "price", "currency"])
    sheet.append(["A1", "Лампа", 15.5, "USD"])
    sheet.append(["A2", "Стул", "price", "EUR"])
    buffer = BytesIO()
    workbook.save(buffer)
    blocks = XlsxParser(LIMITS).parse(buffer.getvalue(), mime_type=XLSX_MIME, source_name="supplier_workbook_v0.5.xlsx")
    result = CatalogExtractionAgent().run(JOB, blocks)
    invalid = {(i["field"], i["raw"]) for i in result.issues if i["type"] == "INVALID_VALUE"}
    assert invalid == {("price", "price")}
    prices = [e.normalized_candidate for e in result.evidence if e.target_field == "price"]
    assert prices == ["15.5"]
    titles = {e.raw_value for e in result.evidence if e.target_field == "title"}
    assert titles == {"Лампа", "Стул"}


def test_model_code_is_normalized() -> None:
    block = ParsedBlock(
        block_family="text",
        block_type="document",
        source_locator="t.txt",
        raw_content="Модель: ab 12\n",
        metadata={},
    )
    (evidence,) = CatalogExtractionAgent().run(JOB, [block]).evidence
    assert evidence.target_field == "model_code" and evidence.normalized_candidate == "AB-12"
