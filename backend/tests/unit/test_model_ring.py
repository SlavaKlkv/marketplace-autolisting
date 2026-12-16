"""Unit-тесты для ModelRing (health-state, cooldown и деградация по бюджету AI)."""

from __future__ import annotations

from decimal import Decimal

import pytest

from app.errors import AppError, ErrorCategory
from app.providers.model_ring import ModelHealth, ModelRing, ModelSlot


def test_model_ring_failover_cooldown_and_recovery() -> None:
    """При повторных сбоях модель уходит в COOLDOWN и восстанавливается после истечения TTL."""
    now = 100.0
    primary = ModelSlot(provider="openrouter", model_id="gpt-4o", estimated_cost=Decimal("0.05"))
    backup = ModelSlot(provider="openrouter", model_id="gpt-4o-mini", estimated_cost=Decimal("0.01"))
    ring = ModelRing([primary, backup], cooldown_s=30.0, failure_threshold=2, clock=lambda: now)

    def flaky(slot: ModelSlot) -> str:
        if slot.model_id == "gpt-4o" and now < 130.0:
            raise TimeoutError("rate limited")
        return f"ok:{slot.model_id}"

    # 1-й сбой: primary -> DEGRADED, ответ от backup
    res1 = ring.execute(flaky)
    assert res1.value == "ok:gpt-4o-mini"
    assert primary.health == ModelHealth.DEGRADED
    assert len(res1.fallback_events) == 1

    # 2-й сбой: primary -> COOLDOWN
    res2 = ring.execute(flaky)
    assert res2.value == "ok:gpt-4o-mini"
    assert primary.health == ModelHealth.COOLDOWN

    # Пока cooldown активен, primary пропускается
    assert [s.model_id for s in ring.available_slots()] == ["gpt-4o-mini"]

    # После истечения cooldown primary восстанавливается и снова работает
    now = 135.0
    res3 = ring.execute(flaky)
    assert res3.value == "ok:gpt-4o"
    assert primary.health == ModelHealth.HEALTHY


def test_model_ring_degrades_to_cheaper_model_on_budget_exceeded() -> None:
    """Если на дорогую модель не хватает бюджета, кольцо переключается на более дешёвую."""
    remaining_budget = Decimal("0.02")
    expensive = ModelSlot(provider="openrouter", model_id="pro", estimated_cost=Decimal("0.05"))
    cheap = ModelSlot(provider="openrouter", model_id="flash", estimated_cost=Decimal("0.01"))
    ring = ModelRing([expensive, cheap])

    def reserve(slot: ModelSlot) -> None:
        if slot.estimated_cost > remaining_budget:
            raise AppError(
                code="AI_BUDGET_EXCEEDED",
                message="budget exceeded",
                category=ErrorCategory.BUSINESS_VALIDATION,
                http_status=402,
            )

    res = ring.execute(lambda s: s.model_id, budget_reserve_fn=reserve)
    assert res.value == "flash"
    assert len(res.fallback_events) == 1
    assert res.fallback_events[0].reason == "budget_exceeded"
    assert res.fallback_events[0].to_model == "openrouter/flash"


def test_model_ring_raises_when_timeout_budget_exceeded() -> None:
    """При превышении timeout_budget_s кольцо прерывает перебор с 504."""
    ticks = iter([0.0, 0.0, 5.0])
    ring = ModelRing([ModelSlot("p", "m1")], clock=lambda: next(ticks))
    with pytest.raises(AppError) as exc_info:
        ring.execute(lambda s: s.model_id, timeout_budget_s=1.0)
    assert exc_info.value.code == "LLM_TIMEOUT_BUDGET_EXCEEDED"
    assert exc_info.value.http_status == 504
