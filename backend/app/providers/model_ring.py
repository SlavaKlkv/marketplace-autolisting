"""Failover-кольцо LLM-моделей с health-state, cooldown и интеграцией с AI-бюджетом."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal
from enum import StrEnum
import time
from typing import TypeVar

from app.errors import AppError, ErrorCategory

T = TypeVar("T")


class ModelHealth(StrEnum):
    """Состояние модели в failover-кольце."""

    HEALTHY = "healthy"
    DEGRADED = "degraded"
    COOLDOWN = "cooldown"
    UNAVAILABLE = "unavailable"


@dataclass
class FallbackEvent:
    """Структурированное событие переключения между моделями кольца."""

    from_model: str
    to_model: str | None
    reason: str
    attempt: int
    timestamp: str = field(default_factory=lambda: datetime.now(UTC).isoformat())


@dataclass
class ModelSlot:
    """Участник failover-кольца с состоянием здоровья и ориентировочной стоимостью."""

    provider: str
    model_id: str
    estimated_cost: Decimal = Decimal("0")
    health: ModelHealth = ModelHealth.HEALTHY
    consecutive_failures: int = 0
    cooldown_until: float = 0.0

    @property
    def full_name(self) -> str:
        return f"{self.provider}/{self.model_id}"


@dataclass(frozen=True)
class RingExecutionResult[R]:
    """Результат вызова через ModelRing с историей переключений."""

    value: R
    used_slot: ModelSlot
    fallback_events: tuple[FallbackEvent, ...]


class ModelRing:
    """Кольцо моделей с авто-восстановлением после cooldown и поддержкой бюджетной деградации."""

    def __init__(
        self,
        slots: Sequence[ModelSlot],
        *,
        cooldown_s: float = 60.0,
        failure_threshold: int = 2,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if not slots:
            raise ValueError("ModelRing требует хотя бы один ModelSlot")
        self._slots = list(slots)
        self._cooldown_s = max(0.0, cooldown_s)
        self._failure_threshold = max(1, failure_threshold)
        self._clock = clock

    @property
    def slots(self) -> tuple[ModelSlot, ...]:
        return tuple(self._slots)

    def _refresh_health(self, slot: ModelSlot, now: float) -> None:
        if slot.health == ModelHealth.COOLDOWN and now >= slot.cooldown_until:
            slot.health = ModelHealth.DEGRADED
            slot.consecutive_failures = 0

    def _mark_success(self, slot: ModelSlot) -> None:
        slot.health = ModelHealth.HEALTHY
        slot.consecutive_failures = 0
        slot.cooldown_until = 0.0

    def _mark_failure(self, slot: ModelSlot, now: float, *, permanent: bool = False) -> None:
        if permanent:
            slot.health = ModelHealth.UNAVAILABLE
            return
        slot.consecutive_failures += 1
        if slot.consecutive_failures >= self._failure_threshold:
            slot.health = ModelHealth.COOLDOWN
            slot.cooldown_until = now + self._cooldown_s
        else:
            slot.health = ModelHealth.DEGRADED

    def available_slots(self) -> list[ModelSlot]:
        """Возвращает модели, доступные для вызова в текущий момент."""
        now = self._clock()
        available: list[ModelSlot] = []
        for slot in self._slots:
            self._refresh_health(slot, now)
            if slot.health in {ModelHealth.HEALTHY, ModelHealth.DEGRADED}:
                available.append(slot)
        return available

    def execute(
        self,
        call_fn: Callable[[ModelSlot], T],
        *,
        budget_reserve_fn: Callable[[ModelSlot], None] | None = None,
        max_attempts: int | None = None,
        timeout_budget_s: float | None = None,
    ) -> RingExecutionResult[T]:
        """Выполняет вызов по кольцу моделей с учётом health-state, cooldown и бюджета AI."""
        started = self._clock()
        candidates = self.available_slots()
        if not candidates:
            raise AppError(
                code="LLM_RING_EXHAUSTED",
                message="Все модели в failover-кольце временно недоступны.",
                category=ErrorCategory.PROVIDER_UNAVAILABLE,
                http_status=503,
                retryable=True,
            )

        limit = max_attempts if max_attempts is not None else len(candidates)
        events: list[FallbackEvent] = []
        last_error: Exception | None = None

        for attempt, slot in enumerate(candidates[:limit], start=1):
            now = self._clock()
            if timeout_budget_s is not None and (now - started) > timeout_budget_s:
                raise AppError(
                    code="LLM_TIMEOUT_BUDGET_EXCEEDED",
                    message="Исчерпан лимит времени на попытки failover-кольца.",
                    category=ErrorCategory.TIMEOUT,
                    http_status=504,
                    retryable=True,
                )

            next_slot = candidates[attempt].full_name if attempt < min(len(candidates), limit) else None

            if budget_reserve_fn is not None:
                try:
                    budget_reserve_fn(slot)
                except AppError as budget_exc:
                    if budget_exc.code == "AI_BUDGET_EXCEEDED":
                        last_error = budget_exc
                        events.append(
                            FallbackEvent(
                                from_model=slot.full_name,
                                to_model=next_slot,
                                reason="budget_exceeded",
                                attempt=attempt,
                            )
                        )
                        continue
                    raise

            try:
                result = call_fn(slot)
            except Exception as exc:
                last_error = exc
                self._mark_failure(slot, self._clock())
                events.append(
                    FallbackEvent(
                        from_model=slot.full_name,
                        to_model=next_slot,
                        reason=type(exc).__name__,
                        attempt=attempt,
                    )
                )
                continue

            self._mark_success(slot)
            return RingExecutionResult(value=result, used_slot=slot, fallback_events=tuple(events))

        if isinstance(last_error, AppError):
            raise last_error
        err_name = type(last_error).__name__ if last_error else "unknown"
        raise AppError(
            code="LLM_RING_FAILED",
            message=f"Все попытки failover-кольца завершились ошибкой: {err_name}",
            category=ErrorCategory.PROVIDER_UNAVAILABLE,
            http_status=503,
            retryable=True,
        )
