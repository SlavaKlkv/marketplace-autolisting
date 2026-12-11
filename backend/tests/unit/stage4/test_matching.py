"""Тесты оценки пар, предложения кандидатов и переходов статусов."""

import pytest

from app.domain.matching import (
    InvalidMatchTransition,
    propose_candidates,
    score_pair,
    transition_status,
)
from app.schemas.enums import MatchCandidateStatus as S
from app.schemas.enums import MatchEntityType

GTIN_A, GTIN_B = "4006381333931", "96385074"


def _p(pid: str, **fields: str) -> dict[str, str]:
    return {"id": pid, **fields}


def test_score_gtin_equal_and_mismatch() -> None:
    assert score_pair({"gtin": GTIN_A}, {"gtin": "4006 3813 33931"}).score == 1.0
    mismatch = score_pair({"gtin": GTIN_A, "model_code": "A"}, {"gtin": GTIN_B, "model_code": "A"})
    assert mismatch.hard_distinct and mismatch.score == 0.0


def test_score_code_brand_title() -> None:
    left = {"model_code": "ab-1", "brand": "Acme", "title": "Стул офисный чёрный"}
    right = {"model_code": "AB 1", "brand": "ACME", "title": "Чёрный офисный стул"}
    result = score_pair(left, right)
    assert result.score == 1.0
    assert result.reasons[0] == "code_equal" and "brand_equal" in result.reasons


def test_score_source_code_counts_and_missing_data() -> None:
    assert score_pair({"source_product_code": "S1"}, {"source_product_code": "S1"}).score == 0.55
    empty = score_pair({}, {})
    assert empty.score == 0.0 and empty.reasons == ()
    different = score_pair({"model_code": "A", "title": "x"}, {"model_code": "B", "title": "y"})
    assert different.score < 0.75


def test_propose_dedups_pairs_and_marks_auto() -> None:
    products = [
        _p("1", model_code="M1", brand="B", title="Стул офисный"),
        _p("2", model_code="M1", brand="B", title="Стул офисный"),
        _p("3", model_code="M1", title="Стол"),
        _p("4", model_code="Z", title="Диван"),
        _p("1", model_code="M1", brand="B", title="Стул офисный"),  # тот же id: самосопоставление пропускается
    ]
    proposals = propose_candidates(products)
    pairs = [(p.left_id, p.right_id) for p in proposals]
    assert ("1", "2") in pairs and ("1", "1") not in pairs
    assert len(pairs) == len(set(map(frozenset, pairs)))
    top = proposals[0]
    assert top.auto_suggested and top.status == S.OPEN and top.entity_type == MatchEntityType.PRODUCT
    review_only = [p for p in proposals if not p.auto_suggested]
    assert all(0.75 <= p.score < 0.92 for p in review_only)


def test_propose_skips_existing_hard_distinct_and_low() -> None:
    products = [
        _p("1", gtin=GTIN_A, model_code="M"),
        _p("2", gtin=GTIN_B, model_code="M"),
        _p("3", model_code="M", brand="B", title="a"),
        _p("4", model_code="Q"),
    ]
    assert propose_candidates(products, existing_pairs={frozenset({"1", "3"}), frozenset({"2", "3"})}) == []
    found = propose_candidates(products, review_threshold=0.5, entity_type=MatchEntityType.VARIANT)
    assert {frozenset((p.left_id, p.right_id)) for p in found} == {
        frozenset({"1", "3"}),
        frozenset({"2", "3"}),
    }
    assert found[0].entity_type == MatchEntityType.VARIANT


def test_propose_invalid_thresholds() -> None:
    with pytest.raises(ValueError, match="review_threshold"):
        propose_candidates([], auto_threshold=0.5, review_threshold=0.9)


@pytest.mark.parametrize("target", [S.CONFIRMED_SAME, S.CONFIRMED_DISTINCT, S.DEFERRED])
def test_transition_from_open(target: S) -> None:
    assert transition_status(S.OPEN, target) == target


@pytest.mark.parametrize(
    ("current", "target"),
    [
        (S.OPEN, S.OPEN),
        (S.CONFIRMED_SAME, S.CONFIRMED_DISTINCT),
        (S.CONFIRMED_DISTINCT, S.OPEN),
        (S.DEFERRED, S.CONFIRMED_SAME),
    ],
)
def test_transition_forbidden(current: S, target: S) -> None:
    with pytest.raises(InvalidMatchTransition):
        transition_status(current, target)
