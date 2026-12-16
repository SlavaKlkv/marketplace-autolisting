"""Тесты группировки строк таблицы и поиска конфликтов."""

from decimal import Decimal
from typing import Any

from app.domain.grouping import detect_conflicts, group_table_rows_into_products

GTIN_A = "4006381333931"
GTIN_B = "96385074"


def test_variants_grouped_under_model() -> None:
    rows = [
        {
            "model_code": "ab-1",
            "title": "Стул офисный",
            "source_product_code": "S1",
            "price": "1 000,50",
            "currency": "rub",
        },
        {
            "model_code": "AB 1",
            "title": "Стул офисный",
            "source_product_code": "S2",
            "price": "1200",
            "currency": "RUB",
        },
    ]
    products = group_table_rows_into_products(rows)
    assert len(products) == 1
    product = products[0]
    assert product["key"] == "model:AB-1"
    assert [v["source_product_code"] for v in product["variants"]] == ["S1", "S2"]
    assert product["variants"][0]["price_amount"] == Decimal("1000.50")
    assert product["variants"][0]["price_currency"] == "RUB"
    assert detect_conflicts(products) == []


def test_key_priority_gtin_title_and_row() -> None:
    rows = [
        # orphan до первого товара → row-ключ (не continuation)
        {"color": "red"},
        {"gtin": GTIN_A, "title": "Лампа"},
        {"title": "  Лампа  настольная "},
        # явный артикул без модели не подменяет model_code: ключ sku:* (не model:* и не row:*)
        {"source_product_code": "X-1"},
    ]
    products = group_table_rows_into_products(rows)
    keys = [p["key"] for p in products]
    assert keys == ["row:0", f"gtin:{GTIN_A}", "title:лампа настольная", "sku:x-1"]
    assert products[-1]["model_code"] is None


def test_empty_rows_skipped_and_title_backfilled() -> None:
    rows: list[dict[str, Any]] = [
        {"a": "", "b": None, "c": "   "},
        {"model_code": "M1", "title": ""},
        {"model_code": "M1", "title": "Заголовок"},
    ]
    (product,) = group_table_rows_into_products(rows)
    assert product["title_raw"] == "Заголовок"
    assert product["title_normalized"] == "заголовок"
    assert product["row_indexes"] == [1, 2]


def test_invalid_values_are_kept_as_issues() -> None:
    rows = [{"model_code": "M", "gtin": "123", "price": "abc", "currency": "zzz", "color": "red"}]
    (product,) = group_table_rows_into_products(rows)
    variant = product["variants"][0]
    assert {i["type"] for i in variant["issues"]} == {"INVALID_GTIN", "INVALID_PRICE", "INVALID_CURRENCY"}
    assert variant["gtin"] is None and variant["price_amount"] is None
    assert variant["attributes"] == {"color": "red"}


def test_explicit_attributes_merged() -> None:
    rows = [{"model_code": "M", "attributes": {"w": "5", "x": ""}, "color": "red"}]
    (product,) = group_table_rows_into_products(rows)
    assert product["variants"][0]["attributes"] == {"w": "5", "color": "red"}


def test_internal_pipeline_keys_excluded_from_attributes() -> None:
    rows = [
        {
            "model_code": "M",
            "color": "red",
            "_sheet_role": "unknown",
            "sheet_role_hint": "catalog",
            "attributes": {"_internal": "x", "material": "steel"},
        }
    ]
    (product,) = group_table_rows_into_products(rows)
    assert product["variants"][0]["attributes"] == {"color": "red", "material": "steel"}


def test_continuation_rows_merge_and_record_conflicts() -> None:
    rows = [
        {"model_code": "M", "title": "T", "color": "red"},
        {"color": "blue", "material": "wood"},
        {"material": "wood"},
    ]
    (product,) = group_table_rows_into_products(rows)
    attrs = product["variants"][0]["attributes"]
    assert attrs == {"color": "red", "material": "wood"}
    assert product["attribute_conflicts"] == [{"field": "color", "kept": "red", "dropped": "blue", "row_index": 1}]
    assert product["row_indexes"] == [0, 1, 2]
    conflicts = detect_conflicts([product])
    assert conflicts[0]["type"] == "ATTRIBUTE_CONFLICT"


def test_orphan_continuation_without_previous_becomes_row_product() -> None:
    (product,) = group_table_rows_into_products([{"color": "red"}])
    assert product["key"] == "row:0"


def test_detect_conflicts_collisions_and_variant_mismatch() -> None:
    # Один SKU (C1) на разных строках схлопывается в один товар — конфликты внутри вариантов.
    # Разные SKU с одним GTIN дают GTIN_COLLISION между товарами.
    rows = [
        {"model_code": "A", "source_product_code": "C1", "gtin": GTIN_A, "price": "10", "currency": "USD"},
        {
            "model_code": "A",
            "source_product_code": "C1",
            "gtin": GTIN_B,
            "price": "12",
            "currency": "EUR",
            "title": "x",
        },
        {"model_code": "B", "source_product_code": "C2", "gtin": GTIN_A, "price": "10", "currency": "USD"},
        {"model_code": "A", "title": "Другое имя", "source_product_code": ""},
    ]
    products = group_table_rows_into_products(rows)
    types = [c["type"] for c in detect_conflicts(products)]
    assert types.count("VARIANT_FIELD_CONFLICT") >= 1
    assert "TITLE_CONFLICT" in types
    assert "GTIN_COLLISION" in types
    assert "CODE_COLLISION" not in types  # C1/C2 — разные коды; слияние по SKU убрало CODE_COLLISION


def test_detect_conflicts_clean_input() -> None:
    assert detect_conflicts([]) == []
