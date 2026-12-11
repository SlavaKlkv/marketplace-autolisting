"""Тесты связей комплектов и валидации графа."""

from decimal import Decimal

import pytest

from app.domain.components import BundleGraphError, build_component_links, validate_bundle_graph


def test_build_links_defaults_and_issues() -> None:
    result = build_component_links(
        "kit",
        [
            {"component_key": "a"},
            {"component_key": "b", "relation_type": "spare_part", "quantity": "2"},
            {"component_key": "a"},  # дубликат
            {"component_key": "c", "relation_type": "???"},
            {"component_key": "d", "quantity": "0"},
            {"component_key": "e", "quantity": "x"},
            {"relation_type": "SPARE_PART"},
        ],
    )
    assert [(link["component"], link["relation_type"], link["quantity"]) for link in result.links] == [
        ("a", "INCLUDED_COMPONENT", Decimal(1)),
        ("b", "SPARE_PART", Decimal(2)),
    ]
    assert [i["type"] for i in result.issues] == [
        "DUPLICATE_LINK",
        "UNKNOWN_RELATION_TYPE",
        "INVALID_QUANTITY",
        "INVALID_QUANTITY",
        "MISSING_COMPONENT_KEY",
    ]


def test_same_component_different_relation_allowed() -> None:
    result = build_component_links(
        "kit",
        [
            {"component_key": "a", "relation_type": "REQUIRED_PART"},
            {"component_key": "a", "relation_type": "SPARE_PART"},
        ],
    )
    assert len(result.links) == 2 and not result.issues


def _link(parent: str, child: str) -> dict[str, str]:
    return {"parent": parent, "component": child}


def test_validate_graph_topological_order() -> None:
    order = validate_bundle_graph([_link("kit", "a"), _link("kit", "b"), _link("a", "c"), _link("b", "c")])
    assert order.index("kit") < order.index("a") < order.index("c")
    assert order.index("b") < order.index("c")
    assert validate_bundle_graph([]) == []


def test_validate_graph_rejects_self_reference() -> None:
    with pytest.raises(BundleGraphError) as info:
        validate_bundle_graph([_link("a", "a")])
    assert info.value.path == ["a", "a"]


def test_validate_graph_rejects_cycle() -> None:
    with pytest.raises(BundleGraphError) as info:
        validate_bundle_graph([_link("a", "b"), _link("b", "c"), _link("c", "a")])
    assert info.value.path[0] == info.value.path[-1]
    assert "Цикл" in str(info.value)
