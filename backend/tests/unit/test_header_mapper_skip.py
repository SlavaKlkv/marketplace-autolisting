"""LLM header mapping не должен вызываться для pivot Field/Value и Variants-листов."""

from __future__ import annotations

from typing import Any

from app.agents.catalog_extraction import _looks_like_key_value_headers
from app.agents.header_mapper import (
    _blocks_for_product_sheets,
    infer_header_mapping,
)


class _BoomProvider:
    """Заглушка ModelProvider: любой LLM-вызов = провал теста."""

    provider_name = "boom"

    def generate_structured(self, **kwargs: Any) -> dict[str, Any]:
        raise AssertionError(f"LLM must not be called: {kwargs}")


def test_key_value_headers_detected() -> None:
    assert _looks_like_key_value_headers(["Field", "Source value"])
    assert _looks_like_key_value_headers(["Поле", "Значение"])
    assert not _looks_like_key_value_headers(["sku", "price", "title"])
    # Строка данных, не шапка KV (иначе pivot ломается на XLSX без is_header_row).
    assert not _looks_like_key_value_headers(["Название", "Oppo K1"])
    assert not _looks_like_key_value_headers(["Name", "Oppo K1"])


def test_infer_header_mapping_skips_key_value_without_llm() -> None:
    blocks = [
        {
            "block_type": "header_cell",
            "raw_content": "Field",
            "source_locator": "doc.docx:table=0:row=0:col=0",
            "metadata": {"row": 0, "col": 0, "is_header_row": "true"},
        },
        {
            "block_type": "header_cell",
            "raw_content": "Source value",
            "source_locator": "doc.docx:table=0:row=0:col=1",
            "metadata": {"row": 0, "col": 1, "is_header_row": "true"},
        },
        {
            "block_type": "cell",
            "raw_content": "Product name",
            "source_locator": "doc.docx:table=0:row=1:col=0",
            "metadata": {"row": 1, "col": 0},
        },
        {
            "block_type": "cell",
            "raw_content": "Espresso",
            "source_locator": "doc.docx:table=0:row=1:col=1",
            "metadata": {"row": 1, "col": 1},
        },
    ]
    assert infer_header_mapping(blocks, provider=_BoomProvider(), known_lookup={}) == {}


def test_blocks_for_product_sheets_drops_variants() -> None:
    blocks = [
        {"block_type": "cell", "metadata": {"sheet": "Products", "sheet_role_hint": "catalog"}},
        {"block_type": "cell", "metadata": {"sheet": "Variants", "sheet_role_hint": "variants"}},
        {"block_type": "cell", "metadata": {"sheet": "Components", "sheet_role_hint": "components"}},
    ]
    filtered = _blocks_for_product_sheets(blocks)
    assert len(filtered) == 1
    assert filtered[0]["metadata"]["sheet"] == "Products"
