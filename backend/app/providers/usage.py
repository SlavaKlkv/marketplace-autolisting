"""Извлечение фактического расхода токенов и стоимости из ответов AI-провайдеров."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any


@dataclass(slots=True, frozen=True)
class AIUsageInfo:
    """Фактический расход токенов и стоимости одного вызова AI-модели."""

    provider: str
    model_id: str
    input_tokens: int | None = None
    output_tokens: int | None = None
    actual_cost: Decimal | None = None
    currency_code: str = "USD"

    @property
    def is_free(self) -> bool:
        """Бесплатная модель (`:free`) или явно нулевая стоимость."""
        if self.model_id.endswith(":free"):
            return True
        return self.actual_cost is not None and self.actual_cost <= 0


def _to_non_negative_int(value: object) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    parsed = int(value)
    return parsed if parsed >= 0 else None


def _to_decimal(value: object) -> Decimal | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        parsed = Decimal(str(value))
    except InvalidOperation:
        return None
    return parsed if parsed >= 0 else None


def extract_openrouter_usage(
    data: dict[str, Any],
    *,
    provider: str,
    model_id: str,
) -> AIUsageInfo | None:
    """Извлекает usage (токены и стоимость, если есть) из ответа OpenRouter."""
    usage = data.get("usage")
    if not isinstance(usage, dict):
        return None
    input_tokens = _to_non_negative_int(usage.get("prompt_tokens"))
    output_tokens = _to_non_negative_int(usage.get("completion_tokens"))
    cost = _to_decimal(usage.get("cost"))
    if model_id.endswith(":free"):
        cost = Decimal(0)
    if input_tokens is None and output_tokens is None and cost is None:
        return None
    return AIUsageInfo(
        provider=provider,
        model_id=model_id,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        actual_cost=cost,
        currency_code="USD",
    )


def extract_gemini_usage(
    data: dict[str, Any],
    *,
    provider: str,
    model_id: str,
) -> AIUsageInfo | None:
    """Извлекает usageMetadata (токены) из ответа Google Gemini API."""
    usage = data.get("usageMetadata")
    if not isinstance(usage, dict):
        return None
    input_tokens = _to_non_negative_int(usage.get("promptTokenCount"))
    output_tokens = _to_non_negative_int(usage.get("candidatesTokenCount"))
    if input_tokens is None and output_tokens is None:
        return None
    return AIUsageInfo(
        provider=provider,
        model_id=model_id,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        actual_cost=None,
        currency_code="USD",
    )


def drain_provider_usage(provider: Any) -> list[AIUsageInfo]:
    """Забирает накопленные AIUsageInfo у провайдера/роутера (или last_usage, если буфера нет)."""
    if provider is None:
        return []
    drain = getattr(provider, "drain_usage", None)
    if callable(drain):
        drained = drain()
        if isinstance(drained, list):
            return [item for item in drained if isinstance(item, AIUsageInfo)]
    last = getattr(provider, "last_usage", None)
    if isinstance(last, AIUsageInfo):
        provider.last_usage = None
        return [last]
    return []
