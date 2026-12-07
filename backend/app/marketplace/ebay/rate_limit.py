"""Центральный лимитер вызовов eBay и блокирующий резерв операции (защита от TOCTOU).

Проверка свободной квоты и её списание выполняются в одной критической секции под `Lock`, поэтому два
потока не могут одновременно «увидеть» один и тот же свободный слот. Резерв (`OperationReservation`)
хранит заранее списанные вызовы многошагового сценария (например, publish): если часть вызовов не
понадобилась, `release()` возвращает их в квоту.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
import threading
import time
from types import TracebackType

from app.marketplace.base import RateLimitExceededError


@dataclass(frozen=True, slots=True)
class RateLimitRule:
    """Не более `limit` вызовов за скользящее окно `window_seconds`."""

    limit: int
    window_seconds: float

    def __post_init__(self) -> None:
        if self.limit < 1 or self.window_seconds <= 0:
            raise ValueError("limit и window_seconds должны быть положительными")


DEFAULT_BUCKET = "default"

# Значения по умолчанию консервативны: фактические call limits eBay зависят от приложения и растут
# после Application Growth Check; для Sandbox лимиты ниже production и задаются конфигурацией.
DEFAULT_RULES: Mapping[str, tuple[RateLimitRule, ...]] = {
    DEFAULT_BUCKET: (RateLimitRule(10, 1.0), RateLimitRule(5000, 86400.0)),
}


class EbayRateLimiter:
    """Потокобезопасный лимитер со скользящими окнами по именованным корзинам (API-группам)."""

    def __init__(
        self,
        rules: Mapping[str, tuple[RateLimitRule, ...]] | None = None,
        *,
        clock: Callable[[], float] = time.monotonic,
        sleeper: Callable[[float], None] = time.sleep,
    ) -> None:
        self._rules: dict[str, tuple[RateLimitRule, ...]] = dict(rules or DEFAULT_RULES)
        self._rules.setdefault(DEFAULT_BUCKET, DEFAULT_RULES[DEFAULT_BUCKET])
        self._clock = clock
        self._sleeper = sleeper
        self._lock = threading.Lock()
        self._stamps: dict[str, list[float]] = {}
        self._blocked_until: dict[str, float] = {}

    def rules_for(self, bucket: str) -> tuple[RateLimitRule, ...]:
        """Правила корзины; неизвестные корзины используют `default`."""
        return self._rules.get(bucket, self._rules[DEFAULT_BUCKET])

    def _stamps_for(self, bucket: str) -> list[float]:
        return self._stamps.setdefault(bucket, [])

    def _try_take(self, bucket: str, cost: int) -> tuple[float, float]:
        """Атомарно проверяет и списывает квоту. Возвращает `(ожидание, отметка)`; ожидание 0.0 — успех."""
        with self._lock:
            now = self._clock()
            stamps = self._stamps_for(bucket)
            rules = self.rules_for(bucket)
            horizon = max(rule.window_seconds for rule in rules)
            stamps[:] = [stamp for stamp in stamps if stamp > now - horizon]
            wait = max(0.0, self._blocked_until.get(bucket, 0.0) - now)
            for rule in rules:
                in_window = [stamp for stamp in stamps if stamp > now - rule.window_seconds]
                overflow = len(in_window) + cost - rule.limit
                if overflow > 0:
                    # Освободится слот, когда протухнет `overflow`-я по возрасту отметка окна
                    wait = max(wait, in_window[overflow - 1] + rule.window_seconds - now)
            if wait > 0:
                return wait, now
            stamps.extend([now] * cost)
            stamps.sort()
            return 0.0, now

    def reserve(self, bucket: str, cost: int = 1, *, timeout: float | None = 30.0) -> OperationReservation:
        """Блокирующе резервирует `cost` вызовов; при превышении `timeout` бросает `RateLimitExceededError`."""
        if cost < 1:
            raise ValueError("cost должен быть >= 1")
        for rule in self.rules_for(bucket):
            if cost > rule.limit:
                raise ValueError(f"Резерв {cost} превышает лимит корзины {bucket!r} ({rule.limit})")
        deadline = None if timeout is None else self._clock() + timeout
        while True:
            wait, stamp = self._try_take(bucket, cost)
            if wait <= 0:
                return OperationReservation(self, bucket, cost, stamp)
            if deadline is not None and self._clock() + wait > deadline:
                raise RateLimitExceededError(
                    f"Лимит вызовов eBay ({bucket}) исчерпан; повторите через {wait:.1f} с.", retry_after=wait
                )
            self._sleeper(wait)

    def penalize(self, bucket: str, retry_after_seconds: float) -> None:
        """Блокирует корзину после HTTP 429 (учёт `Retry-After`)."""
        with self._lock:
            until = self._clock() + max(0.0, retry_after_seconds)
            self._blocked_until[bucket] = max(self._blocked_until.get(bucket, 0.0), until)

    def _refund(self, bucket: str, stamp: float, count: int) -> None:
        """Возвращает неиспользованные вызовы резерва (удаляет их отметки)."""
        with self._lock:
            stamps = self._stamps_for(bucket)
            for _ in range(count):
                if stamp in stamps:
                    stamps.remove(stamp)

    def used(self, bucket: str, window_seconds: float) -> int:
        """Сколько вызовов учтено в окне (для диагностики и тестов)."""
        with self._lock:
            now = self._clock()
            return sum(1 for stamp in self._stamps_for(bucket) if stamp > now - window_seconds)


class OperationReservation:
    """Заранее списанная квота для операции; неиспользованный остаток возвращается в лимитер."""

    def __init__(self, limiter: EbayRateLimiter, bucket: str, cost: int, stamp: float) -> None:
        self._limiter = limiter
        self.bucket = bucket
        self.cost = cost
        self.remaining = cost
        self._stamp = stamp
        self._released = False

    def consume(self, calls: int = 1) -> None:
        """Тратит вызовы резерва; при превышении резерва бросает `RateLimitExceededError`."""
        if self._released or calls > self.remaining:
            raise RateLimitExceededError("Резерв вызовов eBay исчерпан: операция потребовала больше запланированного.")
        self.remaining -= calls

    def release(self) -> None:
        """Возвращает неиспользованные вызовы (идемпотентно)."""
        if self._released:
            return
        self._released = True
        if self.remaining:
            self._limiter._refund(self.bucket, self._stamp, self.remaining)
            self.remaining = 0

    def __enter__(self) -> OperationReservation:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.release()
