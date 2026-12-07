"""Тесты привязки цены: scope подтверждается только при однозначности."""

from decimal import Decimal
from typing import Any

from app.domain.price_scope import bind_price
from app.schemas.enums import EvidenceSourceType

GTIN = "4006381333931"
CANDIDATES: list[dict[str, Any]] = [
    {"id": "p1", "gtin": GTIN, "source_product_code": "S1", "model_code": "M-1"},
    {"id": "p2", "gtin": None, "source_product_code": "S2", "model_code": "M-1"},
    {"id": "p3", "gtin": "96385074", "source_product_code": "S3", "model_code": "M-3"},
]


def _obs(**hints: str) -> dict[str, object]:
    return {
        "amount": "1 500,00",
        "currency": "rub",
        "price_qualifier": "от",
        "price_basis": "за комплект",
        "scope_hints": hints,
    }


def test_confirmed_by_gtin_preserves_qualifier_and_basis() -> None:
    binding = bind_price(_obs(gtin="4006 3813 33931"), CANDIDATES)
    assert binding.scope_confirmed and binding.target_id == "p1" and binding.matched_by == "gtin"
    assert binding.amount == Decimal("1500.00") and binding.currency == "RUB"
    assert binding.price_qualifier == "от" and binding.price_basis == "за комплект"
    observation = binding.as_observation()
    assert observation is not None and observation["target_id"] == "p1"
    assert observation["price_qualifier"] == "от"


def test_confirmed_by_code_and_consistent_second_hint() -> None:
    binding = bind_price(_obs(source_product_code="S2", model_code="m 1"), CANDIDATES)
    assert binding.scope_confirmed and binding.target_id == "p2"
    assert binding.matched_by == "source_product_code"


def test_ambiguous_model_code_not_confirmed() -> None:
    binding = bind_price(_obs(model_code="M-1"), CANDIDATES)
    assert not binding.scope_confirmed
    assert binding.reason == "AMBIGUOUS_SCOPE"
    assert binding.candidate_ids == ["p1", "p2"]
    assert binding.as_observation() is None


def test_conflicting_hints_not_confirmed() -> None:
    binding = bind_price(_obs(gtin=GTIN, source_product_code="S3"), CANDIDATES)
    assert binding.reason == "CONFLICTING_SCOPE"
    assert binding.candidate_ids == ["p1", "p3"]


def test_hint_with_no_match_alongside_match_is_conflict() -> None:
    binding = bind_price(_obs(gtin=GTIN, source_product_code="UNKNOWN"), CANDIDATES)
    assert binding.reason == "CONFLICTING_SCOPE"


def test_narrowing_by_ambiguous_plus_unique() -> None:
    binding = bind_price(_obs(model_code="M-1", source_product_code="S2"), CANDIDATES)
    assert binding.scope_confirmed and binding.target_id == "p2"


def test_no_hints_even_with_single_candidate() -> None:
    binding = bind_price(_obs(), CANDIDATES[:1])
    assert binding.reason == "NO_SCOPE_HINTS" and not binding.scope_confirmed
    assert bind_price({"amount": "1", "currency": "USD"}, CANDIDATES[:1]).reason == "NO_SCOPE_HINTS"


def test_no_match() -> None:
    assert bind_price(_obs(model_code="ZZZ"), CANDIDATES).reason == "NO_MATCH"
    assert bind_price(_obs(gtin="123"), CANDIDATES).reason == "NO_SCOPE_HINTS"


def test_rejects_invalid_amount_currency_and_web_source() -> None:
    assert bind_price({**_obs(gtin=GTIN), "amount": "abc"}, CANDIDATES).reason == "INVALID_AMOUNT"
    assert bind_price({**_obs(gtin=GTIN), "currency": "??"}, CANDIDATES).reason == "INVALID_CURRENCY"
    for source in (EvidenceSourceType.EXTERNAL_WEB, EvidenceSourceType.AI_GENERATED, "EXTERNAL_WEB"):
        binding = bind_price({**_obs(gtin=GTIN), "source_type": source}, CANDIDATES)
        assert binding.reason == "NON_SOURCE_PRICE_REJECTED" and not binding.scope_confirmed
