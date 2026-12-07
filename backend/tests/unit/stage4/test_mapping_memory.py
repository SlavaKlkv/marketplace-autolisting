"""Тесты Mapping Memory: scope и подтверждение."""

from app.domain.mapping_memory import (
    MappingMemoryCandidate,
    apply_candidates,
    build_candidates,
    candidate_to_dict,
    is_applicable,
    scope_fingerprint,
)


def _fp(**overrides: object) -> str:
    params: dict[str, object] = {
        "catalog_profile_fingerprint": "prof-1",
        "source_name": "Price.CSV",
        "document_kind": "price_list",
        "header_signature": ["Артикул", "Цена"],
    }
    params.update(overrides)
    return scope_fingerprint(**params)  # type: ignore[arg-type]


def test_fingerprint_stable_and_scope_sensitive() -> None:
    assert _fp() == _fp(header_signature=["цена", " Артикул "], source_name="price.csv")
    assert len(_fp()) == 64
    assert _fp() != _fp(catalog_profile_fingerprint="prof-2")
    assert _fp() != _fp(document_kind="catalog")
    assert _fp() != _fp(header_signature=["Артикул"])


def test_build_candidates_are_unconfirmed() -> None:
    candidates = build_candidates({"Цена": "price", " ": "x", "Имя": ""}, _fp())
    assert [(c.source_header, c.target_field, c.confirmed) for c in candidates] == [("цена", "price", False)]


def test_is_applicable_requires_scope_and_confirmation() -> None:
    fp = _fp()
    candidate = build_candidates({"Цена": "price"}, fp)[0]
    assert not is_applicable(candidate, current_scope_fingerprint=fp)
    assert is_applicable(candidate, current_scope_fingerprint=fp, require_confirmed=False)
    confirmed = candidate.confirm()
    assert confirmed.confirmed and not candidate.confirmed
    assert is_applicable(confirmed, current_scope_fingerprint=fp)
    assert is_applicable(confirmed, current_scope_fingerprint=fp, header=" ЦЕНА ")
    assert not is_applicable(confirmed, current_scope_fingerprint=fp, header="Артикул")
    assert not is_applicable(confirmed, current_scope_fingerprint=_fp(document_kind="catalog"))


def test_apply_candidates_and_serialization() -> None:
    fp = _fp()
    confirmed = build_candidates({"Цена": "price", "Артикул": "source_product_code"}, fp)
    confirmed = [c.confirm() if c.target_field == "price" else c for c in confirmed]
    other_scope = MappingMemoryCandidate("other", "бренд", "brand", confirmed=True)
    mapping = apply_candidates(
        [*confirmed, other_scope], current_scope_fingerprint=fp, headers=["Цена", "Артикул", "Бренд"]
    )
    assert mapping == {"Цена": "price"}
    assert candidate_to_dict(other_scope)["confirmed"] is True
