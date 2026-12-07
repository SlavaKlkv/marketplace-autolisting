"""Тесты сравнения версий каталога."""

from decimal import Decimal

import pytest

from app.domain.catalog_diff import DuplicateKeyError, diff_products


def _variant(code: str | None, price: str = "10", gtin: str | None = None, row: int = 0) -> dict[str, object]:
    return {
        "row_index": row,
        "source_product_code": code,
        "gtin": gtin,
        "price_amount": Decimal(price),
        "price_currency": "USD",
        "attributes": {},
    }


def _product(key: str, title: str = "T", variants: list[dict[str, object]] | None = None) -> dict[str, object]:
    return {"key": key, "model_code": key, "title_raw": title, "variants": variants or [_variant("c1")]}


def test_added_removed_unchanged() -> None:
    diff = diff_products([_product("a"), _product("b")], [_product("b"), _product("c")])
    assert diff.added == ["c"] and diff.removed == ["a"] and diff.unchanged == ["b"]
    assert diff.has_changes


def test_no_changes() -> None:
    diff = diff_products([_product("a")], [_product("a")])
    assert not diff.has_changes and diff.unchanged == ["a"]


def test_changed_product_and_variant_fields() -> None:
    old = [
        _product(
            "a",
            variants=[_variant("c1"), _variant("c2"), _variant(None, gtin="96385074", row=3), _variant(None, row=4)],
        )
    ]
    new = [
        _product(
            "a",
            title="New",
            variants=[
                _variant("c1", price="11"),
                _variant("c3"),
                _variant(None, gtin="96385074", row=3),
                _variant(None, row=5),
            ],
        )
    ]
    changes = diff_products(old, new).changed["a"]
    fields = {(c["field"], c["old"], c["new"]) for c in changes}
    assert ("title_raw", "T", "New") in fields
    assert ("variant:c1:price_amount", Decimal("10"), Decimal("11")) in fields
    assert ("variant:c3", None, "added") in fields
    assert ("variant:c2", "present", None) in fields
    assert ("variant:row:5", None, "added") in fields
    assert ("variant:row:4", "present", None) in fields


def test_product_without_variants_key() -> None:
    old = [{"key": "a", "title_raw": "x"}]
    assert diff_products(old, [{"key": "a", "title_raw": "x"}]).unchanged == ["a"]


def test_duplicate_keys_rejected() -> None:
    with pytest.raises(DuplicateKeyError):
        diff_products([_product("a"), _product("a")], [])
    with pytest.raises(DuplicateKeyError):
        diff_products([_product("a", variants=[_variant("c"), _variant("c")])], [_product("a")])
