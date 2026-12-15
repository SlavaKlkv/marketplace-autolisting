"""Сегментация ролей листов: Variants/Components не становятся product rows."""

from __future__ import annotations

from app.services.job_pipeline.row_segmentation import segment_table_rows
from app.services.job_pipeline.sheet_roles import SheetRole, guess_sheet_role


def test_guess_sheet_role_taxonomy() -> None:
    assert guess_sheet_role("Products") == SheetRole.CATALOG
    assert guess_sheet_role("Price List") == SheetRole.PRICE_LIST
    assert guess_sheet_role("Variants") == SheetRole.VARIANTS
    assert guess_sheet_role("Components") == SheetRole.COMPONENTS
    assert guess_sheet_role("HiddenMetadata") == SheetRole.METADATA


def test_segment_table_rows_drops_variants_and_components() -> None:
    rows = [
        {"source_product_code": "AUD-001", "title": "Headphones", "price": "149.9"},
        {"source_product_code": "AUD-001-A", "parent_sku": "AUD-001", "color": "Black"},
        {"component_sku": "ACC-CASE-01", "bundle_sku": "AUD-001-KIT", "relation_type": "optional"},
    ]
    locators = [
        {"source_product_code": "wb.xlsx:sheet=Products:cell=A3"},
        {"source_product_code": "wb.xlsx:sheet=Variants:cell=B2"},
        {"component_sku": "wb.xlsx:sheet=Components:cell=B2"},
    ]
    blocks = [
        {
            "block_type": "sheet_summary",
            "metadata": {"sheet": "Products", "sheet_role_hint": "catalog"},
        },
        {
            "block_type": "sheet_summary",
            "metadata": {"sheet": "Variants", "sheet_role_hint": "variants"},
        },
        {
            "block_type": "sheet_summary",
            "metadata": {"sheet": "Components", "sheet_role_hint": "components"},
        },
    ]
    segmented = segment_table_rows(rows, locators, blocks=blocks)
    assert [r["source_product_code"] for r in segmented.product_rows] == ["AUD-001"]
    assert len(segmented.variant_rows) == 1
    assert len(segmented.component_rows) == 1
    assert segmented.skipped_by_role["variants"] == 1
    assert segmented.skipped_by_role["components"] == 1
