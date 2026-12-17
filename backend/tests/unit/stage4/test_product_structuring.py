"""Тесты ProductStructuringAgent."""

from decimal import Decimal
from uuid import uuid4

from app.agents.product_structuring import ProductStructuringAgent
from app.schemas.enums import ProductEntityRole

JOB = uuid4()
GTIN = "4006381333931"


def _rows() -> list[dict[str, str]]:
    return [
        {
            "model_code": "CH-1",
            "title": "Кресло",
            "source_product_code": "CH-1-B",
            "price": "100",
            "currency": "usd",
            "brand": "Acme",
        },
        {"model_code": "CH-1", "title": "Кресло", "source_product_code": "CH-1-W", "price": "110", "currency": "usd"},
        {
            "model_code": "LAMP",
            "title": "Лампа",
            "source_product_code": "L-1",
            "gtin": GTIN,
            "price": "5",
            "currency": "usd",
        },
        {"model_code": "KIT", "title": "Комплект", "source_product_code": "K-1", "price": "200", "currency": "usd"},
        {"title": "Битый", "gtin": "000", "price": "x"},
    ]


def test_roles_variants_and_product_fields() -> None:
    result = ProductStructuringAgent().run(
        JOB,
        _rows(),
        components=[
            {
                "parent_key": "model:KIT",
                "component_key": "model:LAMP",
                "relation_type": "REQUIRED_PART",
                "quantity": "2",
            },
            {"parent_key": "model:KIT", "component_key": "model:CH-1"},
        ],
    )
    products = {p.manufacturer_model_code or p.title_raw: p for p in result.products}
    chair, lamp, kit = products["CH-1"], products["LAMP"], products["KIT"]
    assert chair.entity_role == ProductEntityRole.MODEL and chair.gtin is None and chair.source_product_code is None
    assert chair.brand_name == "Acme"
    assert lamp.entity_role == ProductEntityRole.STANDALONE_SELLABLE
    assert lamp.gtin == GTIN and lamp.source_price_amount == Decimal("5") and lamp.source_price_currency == "USD"
    assert kit.entity_role == ProductEntityRole.BUNDLE and kit.source_product_code == "K-1"
    assert len(result.variants) == 5
    assert {v.source_product_code for v in result.variants if v.product_id == chair.id} == {"CH-1-B", "CH-1-W"}
    assert {(c.parent_product_id, c.component_product_id, c.relation_type, c.quantity) for c in result.components} == {
        (kit.id, lamp.id, "REQUIRED_PART", Decimal(2)),
        (kit.id, chair.id, "INCLUDED_COMPONENT", Decimal(1)),
    }
    types = {c["type"] for c in result.unresolved_conflicts}
    assert {"INVALID_GTIN", "INVALID_PRICE"} <= types


def test_unknown_keys_cycles_and_link_issues_reported() -> None:
    rows = [
        {"model_code": "A", "title": "A"},
        {"model_code": "B", "title": "B"},
    ]
    unknown = ProductStructuringAgent().run(
        JOB,
        rows,
        components=[
            {"parent_key": "model:A", "component_key": "model:ZZZ"},
            {"parent_key": "model:A", "component_key": "model:B", "quantity": "0"},
        ],
    )
    assert {c["type"] for c in unknown.unresolved_conflicts} == {"UNKNOWN_COMPONENT_KEY", "INVALID_QUANTITY"}
    assert unknown.components == []

    cyclic = ProductStructuringAgent().run(
        JOB,
        rows,
        components=[
            {"parent_key": "model:A", "component_key": "model:B"},
            {"parent_key": "model:B", "component_key": "model:A"},
        ],
    )
    assert cyclic.components == []
    assert any(c["type"] == "BUNDLE_GRAPH_INVALID" for c in cyclic.unresolved_conflicts)
    assert all(p.entity_role != ProductEntityRole.BUNDLE for p in cyclic.products)

    self_ref = ProductStructuringAgent().run(
        JOB, rows, components=[{"parent_key": "model:A", "component_key": "model:A"}]
    )
    assert any(c["type"] == "BUNDLE_GRAPH_INVALID" for c in self_ref.unresolved_conflicts)


def test_empty_input() -> None:
    result = ProductStructuringAgent().run(JOB, [])
    assert result.products == [] and result.variants == [] and result.components == []


def test_conflicts_from_grouping_are_surfaced() -> None:
    rows = [
        {"model_code": "A", "source_product_code": "C", "price": "1", "currency": "USD"},
        {"model_code": "A", "source_product_code": "C", "price": "2", "currency": "USD"},
    ]
    result = ProductStructuringAgent().run(JOB, rows)
    assert [c["type"] for c in result.unresolved_conflicts] == ["VARIANT_FIELD_CONFLICT"]


def test_vlm_source_page_is_kept_in_product_metadata() -> None:
    """Строки VLM с номером страницы PDF сохраняют source_pages на товаре (для привязки фото)."""
    rows = [
        {"title": "Lamp A", "_source_page_number": 2},
        {"title": "Lamp B", "_source_page_number": 3},
        {"title": "Lamp A variant", "model_code": "A", "_source_page_number": 2},
    ]
    result = ProductStructuringAgent().run(JOB, rows)
    pages = sorted(tuple(item.source_metadata_raw.get("source_pages") or []) for item in result.products)
    assert pages == [(2,), (2,), (3,)]
    # Служебный ключ строки не стал атрибутом варианта.
    variant_attrs = [v.attributes for v in result.variants]
    assert all("_source_page_number" not in attrs for attrs in variant_attrs)
