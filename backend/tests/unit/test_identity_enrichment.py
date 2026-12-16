"""Нормализация товарной идентичности: model/title → source_product_code."""

from __future__ import annotations

from uuid import uuid4

from app.agents.catalog_extraction import CatalogExtractionAgent
from app.agents.product_structuring import ProductStructuringAgent
from app.domain.grouping import group_table_rows_into_products
from app.domain.identity import enrich_row_identity, extract_leading_product_code


def test_extract_leading_product_code() -> None:
    assert extract_leading_product_code("620-80 浴室柜 Cabinet") == "620-80"
    assert extract_leading_product_code("DOCX-001 Espresso") == "DOCX-001"
    assert extract_leading_product_code("Wireless headphones") is None


def test_enrich_row_identity_from_model_and_title() -> None:
    from_model = enrich_row_identity({"model_code": "PPTX-001", "title": "Scooter"})
    assert from_model["source_product_code"] == "PPTX-001"

    from_title = enrich_row_identity({"title": "615-100 浴室柜 Cabinet"})
    assert from_title["source_product_code"] == "615-100"
    assert from_title["model_code"] == "615-100"


def test_enrich_row_identity_keeps_sku_out_of_model_code() -> None:
    """Артикул не подставляется в модель: «Артикул: …» без «Модель: …» оставляет модель пустой."""
    row = enrich_row_identity({"source_product_code": "DEMO-SNK-001", "title": "Кроссовки"})
    assert row["source_product_code"] == "DEMO-SNK-001"
    assert "model_code" not in row


def test_grouping_promotes_title_code_to_sku() -> None:
    products = group_table_rows_into_products([{"title": "620-80 浴室柜 Cabinet", "price": "1200", "currency": "CNY"}])
    assert len(products) == 1
    assert products[0]["source_product_code"] == "620-80"
    assert products[0]["variants"][0]["source_product_code"] == "620-80"


def test_product_structuring_falls_back_to_model_code() -> None:
    job_id = uuid4()
    result = ProductStructuringAgent().run(
        job_id,
        [{"model_code": "PPTX-001", "title": "Foldable Electric Scooter"}],
    )
    assert len(result.products) == 1
    assert result.products[0].source_product_code == "PPTX-001"


def test_pivot_kv_price_with_currency_does_not_crash_evidence() -> None:
    """DOCX Field/Value: price «USD 289.00» → currency без отдельного locator."""
    blocks = [
        {
            "block_type": "header_cell",
            "raw_content": "Field",
            "source_locator": "doc.docx:table=0:row=0:col=0",
            "metadata": {"row": 0, "col": 0, "is_header_row": "true", "coordinate": "A1"},
        },
        {
            "block_type": "header_cell",
            "raw_content": "Source value",
            "source_locator": "doc.docx:table=0:row=0:col=1",
            "metadata": {"row": 0, "col": 1, "is_header_row": "true", "coordinate": "B1"},
        },
        {
            "block_type": "cell",
            "raw_content": "Manufacturer model code",
            "source_locator": "doc.docx:table=0:row=1:col=0",
            "metadata": {"row": 1, "col": 0, "coordinate": "A2"},
        },
        {
            "block_type": "cell",
            "raw_content": "DOCX-001",
            "source_locator": "doc.docx:table=0:row=1:col=1",
            "metadata": {"row": 1, "col": 1, "coordinate": "B2"},
        },
        {
            "block_type": "cell",
            "raw_content": "Product name",
            "source_locator": "doc.docx:table=0:row=2:col=0",
            "metadata": {"row": 2, "col": 0, "coordinate": "A3"},
        },
        {
            "block_type": "cell",
            "raw_content": "Espresso Coffee Machine",
            "source_locator": "doc.docx:table=0:row=2:col=1",
            "metadata": {"row": 2, "col": 1, "coordinate": "B3"},
        },
        {
            "block_type": "cell",
            "raw_content": "Price",
            "source_locator": "doc.docx:table=0:row=3:col=0",
            "metadata": {"row": 3, "col": 0, "coordinate": "A4"},
        },
        {
            "block_type": "cell",
            "raw_content": "USD 289.00",
            "source_locator": "doc.docx:table=0:row=3:col=1",
            "metadata": {"row": 3, "col": 1, "coordinate": "B4"},
        },
    ]
    agent = CatalogExtractionAgent()
    result = agent.run(uuid4(), blocks)
    fields = {e.target_field for e in result.evidence}
    assert "model_code" in fields or "source_product_code" in fields or "title" in fields
    assert "price" in fields
    assert "currency" in fields
    rows, _ = agent.extract_rows(blocks)
    assert len(rows.rows) == 1
    assert rows.rows[0].get("model_code") == "DOCX-001" or rows.rows[0].get("source_product_code")
    assert rows.rows[0]["currency"] in {"USD", "usd", "$"}
