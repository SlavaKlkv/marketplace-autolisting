"""Сводка AIUsageRecord: actual / estimated / unknown и cost per approved card."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

COST_QUANTUM = Decimal("0.000001")


@dataclass(slots=True)
class AIUsageSummary:
    """Свод по AIUsageRecord: стоимость делится на actual / estimated / unknown (без смешения)."""

    calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    tokens_unknown_calls: int = 0
    actual_amount: Decimal = field(default_factory=lambda: Decimal(0))
    estimated_amount: Decimal = field(default_factory=lambda: Decimal(0))
    actual_calls: int = 0
    estimated_calls: int = 0
    unknown_calls: int = 0
    currency: str = "USD"

    @property
    def cost_unknown(self) -> bool:
        """Есть вызовы без известной стоимости: итог неполный."""
        return self.unknown_calls > 0

    def as_metrics(self) -> dict[str, Any]:
        return {
            "calls": self.calls,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "tokens_unknown_calls": self.tokens_unknown_calls,
            "cost": {
                "actual": format(self.actual_amount, "f"),
                "estimated": format(self.estimated_amount, "f"),
                "unknown_calls": self.unknown_calls,
                "actual_calls": self.actual_calls,
                "estimated_calls": self.estimated_calls,
                "unknown": self.cost_unknown,
                "currency": self.currency,
            },
        }


def summarize_ai_usage(records: Iterable[Any], currency: str = "USD") -> AIUsageSummary:
    """Классифицирует вызовы: фактическая стоимость → actual; только оценка → estimated; иначе unknown.

    Запись в другой валюте нельзя сложить без курса — она считается unknown.
    """
    summary = AIUsageSummary(currency=currency)
    for record in records:
        summary.calls += 1
        if record.input_tokens is None and record.output_tokens is None:
            summary.tokens_unknown_calls += 1
        summary.input_tokens += int(record.input_tokens or 0)
        summary.output_tokens += int(record.output_tokens or 0)
        if record.currency_code != currency:
            summary.unknown_calls += 1
        elif record.actual_amount is not None:
            summary.actual_amount += Decimal(str(record.actual_amount))
            summary.actual_calls += 1
        elif record.estimated_amount is not None:
            summary.estimated_amount += Decimal(str(record.estimated_amount))
            summary.estimated_calls += 1
        else:
            summary.unknown_calls += 1
    return summary


def cost_per_approved_card(summary: AIUsageSummary, approved_cards: int) -> dict[str, Any]:
    """AI cost per approved card с явным основанием значения (actual / actual+estimated / неполно)."""
    if approved_cards <= 0:
        return {"value": None, "basis": "no_approved_cards", "approved_cards": 0, "currency": summary.currency}
    total = summary.actual_amount + summary.estimated_amount
    if summary.estimated_calls == 0:
        basis = "actual"
    else:
        basis = "actual_plus_estimated"
    if summary.cost_unknown:
        basis = "incomplete_unknown_costs"
    value = (total / approved_cards).quantize(COST_QUANTUM, rounding=ROUND_HALF_UP)
    return {
        "value": format(value, "f"),
        "basis": basis,
        "approved_cards": approved_cards,
        "currency": summary.currency,
    }
