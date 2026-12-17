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
    assert by_field[("price", "1 200,50")].normalized_candidate == "1200.5"
    assert by_field[("currency", "руб.")].normalized_candidate == "RUB"
    assert by_field[("title", "Стул  офисный")].normalized_candidate == "Стул офисный"
    assert result.evidence_locators[str(gtin.id)] == "catalog.csv:row=1:col=2"
    # «Цвет» → каноническое color; невалидные значения → issues
    assert by_field[("color", "чёрный")].normalized_candidate == "чёрный"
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
        "color": "чёрный",
    }
    assert extraction.locators[0]["color"] == "catalog.csv:row=1:col=5"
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
    # «Примечание» → каноническое description
    assert got == {
        ("source_product_code", "AB-1"),
        ("gtin", GTIN),
        ("price", "1990"),
        ("description", "не поле"),
    }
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


def _office_cell(source: str, table: str, row: int, col: int, text: str, *, header: bool) -> dict[str, object]:
    return {
        "block_family": "table",
        "block_type": "header_cell" if header else "cell",
        "source_locator": f"{source}:{table}:row={row}:col={col}",
        "raw_content": text,
        "metadata": {"is_header_row": "true" if header else "false"},
    }


def test_docx_key_value_sheet_becomes_one_product() -> None:
    """Лист Field/Source value без metadata.row собирается в одну карточку, а не в строки абзацев."""
    sheet = [
        (0, "Field", "Source value", True),
        (1, "Manufacturer model code", "SYN-FMT-001", False),
        (2, "Product name", "Bathroom vanity cabinet", False),
        (3, "Dimensions", "800 x 450 x 500 mm", False),
        (4, "Material", "MDF", False),
        (5, "Color", "Matte grey", False),
        (6, "Price", "USD 240.00", False),
    ]
    blocks = [
        _office_cell("supplier_document.docx", "table=0", row, col, text, header=header)
        for row, left, right, header in sheet
        for col, text in ((0, left), (1, right))
    ]
    extraction, issues = CatalogExtractionAgent().extract_rows(blocks)
    assert issues == []
    assert extraction.rows == [
        {
            "model_code": "SYN-FMT-001",
            "title": "Bathroom vanity cabinet",
            "dimensions": "800 x 450 x 500 mm",
            "material": "MDF",
            "color": "Matte grey",
            "price": "240",
            "currency": "USD",
        }
    ]
    assert extraction.locators[0]["title"].endswith(":row=2:col=1")


def _xlsx_cell(sheet: str, row: int, col_letter: str, text: str) -> dict[str, object]:
    """Ячейка как у XlsxParser: без is_header_row, только coordinate."""
    return {
        "block_family": "table",
        "block_type": "cell",
        "source_locator": f"характеристики.xlsx:sheet={sheet}:cell={col_letter}{row}",
        "raw_content": text,
        "metadata": {
            "sheet": sheet,
            "coordinate": f"{col_letter}{row}",
            "extraction_route": "DETERMINISTIC",
        },
    }


def test_xlsx_pole_znachenie_sheet_pivots_without_header_metadata() -> None:
    """XLSX «Поле|Значение»: без is_header_row не брать «Название|товар» как шапку."""
    rows = [
        (1, "Поле", "Значение"),
        (2, "Название", "Oppo K1"),
        (3, "Артикул", "SMA-OPP-OPP-127"),
        (4, "Бренд", "Oppo"),
        (5, "Цена", "299.99 USD"),
        (6, "Цвет", "нет в источнике"),
        (7, "Гарантия", "1 month warranty"),
    ]
    blocks = [
        cell
        for row_no, left, right in rows
        for cell in (_xlsx_cell("Список", row_no, "A", left), _xlsx_cell("Список", row_no, "B", right))
    ]
    extraction, issues = CatalogExtractionAgent().extract_rows(blocks)
    assert issues == []
    assert len(extraction.rows) == 1
    row = extraction.rows[0]
    assert row["title"] == "Oppo K1"
    assert row["source_product_code"] == "SMA-OPP-OPP-127"
    assert row["brand"] == "Oppo"
    assert row["price"] == "299.99"
    assert row["currency"] == "USD"
    assert row["color"] == "нет в источнике"
    assert row.get("Гарантия") == "1 month warranty"


def test_labeled_slide_and_text_become_product_rows() -> None:
    blocks = [
        {
            "block_family": "text",
            "block_type": "shape_text",
            "source_locator": "supplier_presentation.pptx:slide=1:shape=0",
            "raw_content": ("Model: SYN-FMT-001\nName: Bathroom vanity cabinet\nPrice: USD 240.00\nColor: Matte grey"),
        },
        {
            "block_family": "text",
            "block_type": "document",
            "source_locator": "supplier_free_text_v0.3.txt",
            "raw_content": "Supplier SKU: TXT-009\nModel: TXT-A\nPrice: EUR 12.50 / pc\nNote: ignore this",
        },
    ]
    rows = CatalogExtractionAgent().extract_labeled_rows(blocks)
    assert rows[0]["title"] == "Bathroom vanity cabinet"
    assert rows[0]["model_code"] == "SYN-FMT-001"
    assert rows[0]["price"] == "240"
    assert rows[0]["currency"] == "USD"
    assert rows[1]["source_product_code"] == "TXT-009"
    assert rows[1]["model_code"] == "TXT-A"
    assert rows[1]["price"] == "12.5"
    assert rows[1]["currency"] == "EUR"
    assert rows[1]["description"] == "ignore this"


def test_docx_labeled_paragraphs_merge_into_one_product() -> None:
    """Подписанные абзацы одного DOCX — один товар, а не товар на каждый абзац."""
    blocks = [
        {
            "block_family": "text",
            "block_type": "paragraph",
            "source_locator": "laptop.docx:paragraph=0",
            "raw_content": "Наименование: Ноутбук, серый",
            "metadata": {},
        },
        {
            "block_family": "text",
            "block_type": "paragraph",
            "source_locator": "laptop.docx:paragraph=1",
            "raw_content": "Артикул: DEMO-LTP-001",
            "metadata": {},
        },
        {
            "block_family": "text",
            "block_type": "paragraph",
            "source_locator": "laptop.docx:paragraph=2",
            "raw_content": "Цена: 100000 RUB",
            "metadata": {},
        },
        {
            "block_family": "text",
            "block_type": "paragraph",
            "source_locator": "laptop.docx:paragraph=3",
            "raw_content": "Описание: Серый портативный ноутбук",
            "metadata": {},
        },
    ]
    rows = CatalogExtractionAgent().extract_labeled_rows(blocks)
    assert len(rows) == 1
    assert rows[0]["title"] == "Ноутбук, серый"
    assert rows[0]["source_product_code"] == "DEMO-LTP-001"
    assert rows[0]["price"] == "100000"
    assert rows[0]["currency"] == "RUB"
    assert rows[0]["description"] == "Серый портативный ноутбук"


def test_docx_unit_only_paragraph_attaches_price_to_current_product() -> None:
    """Абзац «100000 RUB» без подписи — цена предыдущего товара этого же документа."""
    blocks = [
        {
            "block_family": "text",
            "block_type": "paragraph",
            "source_locator": "laptop.docx:paragraph=0",
            "raw_content": "Артикул: DEMO-LTP-001",
            "metadata": {},
        },
        {
            "block_family": "text",
            "block_type": "paragraph",
            "source_locator": "laptop.docx:paragraph=1",
            "raw_content": "100000 RUB",
            "metadata": {},
        },
    ]
    rows = CatalogExtractionAgent().extract_labeled_rows(blocks)
    assert len(rows) == 1
    assert rows[0] == {"source_product_code": "DEMO-LTP-001", "price": "100000", "currency": "RUB"}


def test_docx_paragraphs_with_new_identity_start_next_product() -> None:
    """Упоминание другого названия или SKU в абзаце начинает следующий товар."""
    blocks = [
        {
            "block_family": "text",
            "block_type": "paragraph",
            "source_locator": "catalog.docx:paragraph=0",
            "raw_content": "Наименование: Стол",
            "metadata": {},
        },
        {
            "block_family": "text",
            "block_type": "paragraph",
            "source_locator": "catalog.docx:paragraph=1",
            "raw_content": "Артикул: SKU-1",
            "metadata": {},
        },
        {
            "block_family": "text",
            "block_type": "paragraph",
            "source_locator": "catalog.docx:paragraph=2",
            "raw_content": "Цена: 100 RUB",
            "metadata": {},
        },
        {
            "block_family": "text",
            "block_type": "paragraph",
            "source_locator": "catalog.docx:paragraph=3",
            "raw_content": "Наименование: Стул",
            "metadata": {},
        },
        {
            "block_family": "text",
            "block_type": "paragraph",
            "source_locator": "catalog.docx:paragraph=4",
            "raw_content": "Артикул: SKU-2",
            "metadata": {},
        },
        {
            "block_family": "text",
            "block_type": "paragraph",
            "source_locator": "catalog.docx:paragraph=5",
            "raw_content": "Цена: 200 RUB",
            "metadata": {},
        },
    ]
    rows = CatalogExtractionAgent().extract_labeled_rows(blocks)
    assert [(row["title"], row["source_product_code"], row["price"]) for row in rows] == [
        ("Стол", "SKU-1", "100"),
        ("Стул", "SKU-2", "200"),
    ]


def test_docx_paragraphs_of_different_files_do_not_merge() -> None:
    """Абзацы из разных файлов — разные товары, даже если SKU не задан."""
    blocks = [
        {
            "block_family": "text",
            "block_type": "paragraph",
            "source_locator": "first.docx:paragraph=0",
            "raw_content": "Артикул: A-1",
            "metadata": {},
        },
        {
            "block_family": "text",
            "block_type": "paragraph",
            "source_locator": "second.docx:paragraph=0",
            "raw_content": "Наименование: Второй товар",
            "metadata": {},
        },
    ]
    rows = CatalogExtractionAgent().extract_labeled_rows(blocks)
    assert len(rows) == 2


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


def test_notes_without_title_does_not_duplicate_description() -> None:
    """Колонка Notes без названия товара даёт title, но не дублирует его в необязательный description."""
    content = (
        "Supplier SKU,Model,Price,Currency,Scope,Dimensions,Notes\n"
        "TEST-VNT-800-OAK,VNT-800,329,USD,set,800x450x520 mm,Cabinet + basin\n"
    )
    blocks = CsvParser(LIMITS).parse(content.encode(), mime_type="text/csv", source_name="price.csv")
    extraction, issues = CatalogExtractionAgent().extract_rows(blocks)
    assert issues == []
    row = extraction.rows[0]
    assert row["title"] == "Cabinet + basin"
    assert "description" not in row
    assert "description" not in extraction.locators[0]


def test_notes_with_separator_keeps_title_and_description() -> None:
    """Если в Notes есть разделитель, title — до него, а полный текст остаётся описанием."""
    content = 'SKU,Notes\nA1,"Стул офисный — мягкая обивка, чёрный"\n'
    blocks = CsvParser(LIMITS).parse(content.encode(), mime_type="text/csv", source_name="price.csv")
    extraction, _issues = CatalogExtractionAgent().extract_rows(blocks)
    row = extraction.rows[0]
    assert row["title"] == "Стул офисный"
    assert row["description"] == "Стул офисный — мягкая обивка, чёрный"


def test_long_notes_without_separator_truncates_title_and_keeps_description() -> None:
    """Длинная заметка без разделителя: заголовок обрезается по словам, описание остаётся полным."""
    long_note = (
        "The Oppo K1 series offers a range of smartphones with various features and specifications. "
        "Known for their stylish design and reliable performance, the Oppo K1 series caters to diverse "
        "user preferences."
    )
    content = f'Supplier SKU,Notes\nA1,"{long_note}"\n'
    blocks = CsvParser(LIMITS).parse(content.encode(), mime_type="text/csv", source_name="price.csv")
    extraction, _issues = CatalogExtractionAgent().extract_rows(blocks)
    row = extraction.rows[0]
    assert row["title"] and row["title"] != long_note
    assert len(row["title"]) <= 120
    assert row["description"] == long_note
    assert long_note.startswith(row["title"])
