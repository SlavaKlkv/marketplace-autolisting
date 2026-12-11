"""Тесты разрешения связей блоков и межДокументных ссылок."""

from app.domain.block_relations import resolve_cross_document_refs, resolve_relations


def _b(block_id: str, block_type: str = "text", doc: str = "d1", page: int = 1, **extra: object) -> dict[str, object]:
    return {"id": block_id, "block_type": block_type, "document_id": doc, "page": page, **extra}


def test_explicit_relations() -> None:
    blocks = [
        _b("p", "table"),
        _b("c", "text", parent_id="p", continues=["p"], refs=["p", "p"]),
    ]
    result = resolve_relations(blocks)
    kinds = sorted((r["relation_type"], r["basis"]) for r in result.relations)
    assert kinds == [("BELONGS_TO", "EXPLICIT"), ("CONTINUES", "EXPLICIT"), ("REFERENCES", "EXPLICIT")]
    assert result.conflicts == []


def test_conflicting_single_targets_not_collapsed() -> None:
    result = resolve_relations([_b("x"), _b("y"), _b("c", parent_id=["x", "y"])])
    assert result.relations == []
    assert result.conflicts == [
        {"type": "AMBIGUOUS_RELATION", "relation": "BELONGS_TO", "source": "c", "targets": ["x", "y"]}
    ]


def test_dangling_and_self_refs() -> None:
    result = resolve_relations([_b("a", refs="missing", parent_id="a")])
    assert {c["type"] for c in result.conflicts} == {"DANGLING_REF", "SELF_RELATION"}
    assert result.relations == []


def test_empty_hints_ignored() -> None:
    assert resolve_relations([_b("a", refs=[], parent_id="")]).relations == []


def test_caption_heuristic_single_neighbour() -> None:
    result = resolve_relations([_b("img", "image"), _b("cap", "caption")])
    assert result.relations == [{"source": "cap", "target": "img", "relation_type": "CAPTION_OF", "basis": "HEURISTIC"}]


def test_caption_ambiguous_between_two_neighbours() -> None:
    result = resolve_relations([_b("i1", "image"), _b("cap", "caption"), _b("i2", "table")])
    assert result.relations == []
    assert result.conflicts[0]["type"] == "AMBIGUOUS_CAPTION"
    assert result.conflicts[0]["targets"] == ["i1", "i2"]


def test_caption_neighbour_on_other_page_ignored() -> None:
    result = resolve_relations([_b("img", "image", page=2), _b("cap", "caption", page=1)])
    assert result.relations == [] and result.conflicts == []


def test_caption_with_explicit_or_conflicting_hint_skips_heuristic() -> None:
    explicit = resolve_relations([_b("img", "image"), _b("cap", "caption", caption_for="img")])
    assert [r["basis"] for r in explicit.relations] == ["EXPLICIT"]
    conflicting = resolve_relations([_b("i1", "image"), _b("cap", "caption", caption_for=["i1", "zz"])])
    assert conflicting.relations == []
    assert [c["type"] for c in conflicting.conflicts] == ["AMBIGUOUS_RELATION"]


def test_cross_document_resolution() -> None:
    blocks = [
        _b("def", doc="catalog", defines=["SKU-1"]),
        _b("use", doc="prices", cites=["SKU-1"]),
    ]
    result = resolve_cross_document_refs(blocks)
    assert result.relations == [
        {
            "source": "use",
            "target": "def",
            "relation_type": "REFERENCES",
            "basis": "CROSS_DOCUMENT",
            "code": "SKU-1",
        }
    ]


def test_cross_document_ambiguous_unresolved_and_same_document() -> None:
    blocks = [
        _b("d1", doc="a", defines=["X"]),
        _b("d2", doc="b", defines="X"),
        _b("use", doc="c", cites=["X", "NOPE"]),
        _b("same", doc="a", cites=["X"], defines=["Y"]),
    ]
    result = resolve_cross_document_refs(blocks)
    by_type = {c["type"]: c for c in result.conflicts}
    assert by_type["AMBIGUOUS_CROSS_REF"]["targets"] == ["d1", "d2"]
    assert by_type["UNRESOLVED_CROSS_REF"]["code"] == "NOPE"
    # «same» (док. a) видит определение X только в документе b → однозначная связь
    assert [(r["source"], r["target"]) for r in result.relations] == [("same", "d2")]
