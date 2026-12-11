"""Привязка цены к товару/варианту: scope подтверждается только при однозначном совпадении."""

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from app.domain.normalization import (
    normalize_currency,
    normalize_gtin,
    normalize_model_code,
    parse_decimal_amount,
)
from app.schemas.enums import EvidenceSourceType

# Порядок идентификаторов от самого строгого к самому слабому
_SCOPE_TIERS: tuple[tuple[str, str], ...] = (
    ("gtin", "gtin"),
    ("source_product_code", "source_product_code"),
    ("model_code", "model_code"),
)


@dataclass(slots=True)
class PriceBinding:
    """Итог привязки цены; qualifier/basis сохраняются как в источнике."""

    scope_confirmed: bool
    reason: str
    target_id: str | None = None
    matched_by: str | None = None
    candidate_ids: list[str] = field(default_factory=list)
    amount: Decimal | None = None
    currency: str | None = None
    price_qualifier: str | None = None
    price_basis: str | None = None

    def as_observation(self) -> dict[str, Any] | None:
        """Возвращает PriceObservation только при подтверждённом scope, иначе None."""
        if not self.scope_confirmed:
            return None
        return {
            "target_id": self.target_id,
            "amount": self.amount,
            "currency": self.currency,
            "price_qualifier": self.price_qualifier,
            "price_basis": self.price_basis,
            "matched_by": self.matched_by,
        }


def _normalize_candidate(kind: str, value: Any) -> str | None:
    """Нормализует идентификатор по типу, чтобы сравнение было устойчивым к форматированию."""
    if value in (None, ""):
        return None
    if kind == "gtin":
        return normalize_gtin(str(value))
    if kind == "model_code":
        return normalize_model_code(str(value))
    return str(value).strip() or None


def bind_price(observation: dict[str, Any], candidates: list[dict[str, Any]]) -> PriceBinding:
    """Привязывает цену к единственному кандидату по самому строгому совпавшему идентификатору."""
    amount = parse_decimal_amount(observation.get("amount"))
    currency = normalize_currency(observation.get("currency"))
    qualifier, basis = observation.get("price_qualifier"), observation.get("price_basis")

    def result(ok: bool, reason: str, **extra: Any) -> PriceBinding:
        """Собирает итог с сохранением суммы, валюты, qualifier и basis."""
        return PriceBinding(
            ok, reason, amount=amount, currency=currency, price_qualifier=qualifier, price_basis=basis, **extra
        )

    source = observation.get("source_type", EvidenceSourceType.SOURCE_DOCUMENT)
    if source != EvidenceSourceType.SOURCE_DOCUMENT:
        return result(False, "NON_SOURCE_PRICE_REJECTED")
    if amount is None:
        return result(False, "INVALID_AMOUNT")
    if currency is None:
        return result(False, "INVALID_CURRENCY")
    hints = observation.get("scope_hints") or {}
    tier_matches: list[tuple[str, list[str]]] = []
    for hint_key, cand_key in _SCOPE_TIERS:
        wanted = _normalize_candidate(hint_key, hints.get(hint_key))
        if wanted is None:
            continue
        ids = [str(c["id"]) for c in candidates if _normalize_candidate(hint_key, c.get(cand_key)) == wanted]
        tier_matches.append((hint_key, ids))
    if not tier_matches:
        return result(False, "NO_SCOPE_HINTS")
    unique = {ids[0] for _, ids in tier_matches if len(ids) == 1}
    all_ids = sorted({i for _, ids in tier_matches for i in ids})
    if not unique:
        if not all_ids:
            return result(False, "NO_MATCH")
        kind = next(k for k, ids in tier_matches if len(ids) > 1)
        return result(False, "AMBIGUOUS_SCOPE", matched_by=kind, candidate_ids=all_ids)
    target = next(iter(unique))
    # Любой другой указанный идентификатор не должен противоречить найденной цели
    if len(unique) > 1 or any(target not in ids for _, ids in tier_matches):
        return result(False, "CONFLICTING_SCOPE", candidate_ids=all_ids)
    kind = next(k for k, ids in tier_matches if len(ids) == 1)
    return result(True, "CONFIRMED", target_id=target, matched_by=kind, candidate_ids=[target])
