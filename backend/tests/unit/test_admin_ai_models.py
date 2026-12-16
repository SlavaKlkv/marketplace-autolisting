"""Unit-тесты агрегации расхода AI-моделей для административного API."""

from __future__ import annotations

from decimal import Decimal
from types import SimpleNamespace
from typing import Any, cast
from unittest.mock import MagicMock
from uuid import uuid4

from app.api.v1.admin.queries import load_job_ai_models


def _mock_session(records: list[Any]) -> MagicMock:
    session = MagicMock()
    session.execute.return_value.scalars.return_value = records
    return session


def test_load_job_ai_models_aggregates_paid_and_free_models() -> None:
    """Агрегирует вызовы, токены и стоимость по паре (provider, model_id)."""
    records = [
        SimpleNamespace(
            provider="openrouter",
            model_id="openai/gpt-4o-mini",
            input_tokens=1000,
            output_tokens=200,
            actual_amount=Decimal("0.002500"),
            estimated_amount=None,
            currency_code="USD",
        ),
        SimpleNamespace(
            provider="openrouter",
            model_id="openai/gpt-4o-mini",
            input_tokens=500,
            output_tokens=100,
            actual_amount=None,
            estimated_amount=Decimal("0.001000"),
            currency_code="USD",
        ),
        SimpleNamespace(
            provider="openrouter",
            model_id="google/gemini-2.5-flash:free",
            input_tokens=3000,
            output_tokens=800,
            actual_amount=None,
            estimated_amount=None,
            currency_code="USD",
        ),
    ]
    result = load_job_ai_models(cast(Any, _mock_session(records)), uuid4())

    assert len(result) == 2
    paid = result[0]
    assert paid.provider == "openrouter"
    assert paid.model_id == "openai/gpt-4o-mini"
    assert paid.calls == 2
    assert paid.input_tokens == 1500
    assert paid.output_tokens == 300
    assert paid.is_paid is True
    assert paid.cost_amount == Decimal("0.003500")
    assert paid.cost_estimated is True
    assert paid.currency_code == "USD"

    free = result[1]
    assert free.model_id == "google/gemini-2.5-flash:free"
    assert free.calls == 1
    assert free.input_tokens == 3000
    assert free.output_tokens == 800
    assert free.is_paid is False
    assert free.cost_amount is None
    assert free.cost_estimated is False
