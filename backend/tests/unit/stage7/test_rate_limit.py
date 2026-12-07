"""Центральный лимитер и блокирующий резерв (TOCTOU-безопасность)."""

from __future__ import annotations

import threading

import pytest

from app.marketplace.base import RateLimitExceededError
from app.marketplace.ebay.rate_limit import EbayRateLimiter, RateLimitRule


class Clock:
    def __init__(self) -> None:
        self.now = 100.0
        self.sleeps: list[float] = []

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


def make(rules: dict[str, tuple[RateLimitRule, ...]], clock: Clock) -> EbayRateLimiter:
    return EbayRateLimiter(rules, clock=clock, sleeper=clock.sleep)


def test_rule_validation() -> None:
    with pytest.raises(ValueError):
        RateLimitRule(0, 1.0)
    with pytest.raises(ValueError):
        RateLimitRule(1, 0)


def test_reserve_blocks_until_window_frees() -> None:
    """При исчерпанном окне reserve ждёт (sleep) и затем выдаёт резерв."""
    clock = Clock()
    limiter = make({"inv": (RateLimitRule(2, 10.0),)}, clock)
    limiter.reserve("inv", 2)
    reservation = limiter.reserve("inv", 1)

    assert clock.sleeps == [pytest.approx(10.0)]
    assert reservation.remaining == 1
    assert limiter.used("inv", 10.0) == 1


def test_reserve_timeout_raises_with_retry_after() -> None:
    clock = Clock()
    limiter = make({"inv": (RateLimitRule(1, 60.0),)}, clock)
    limiter.reserve("inv")
    with pytest.raises(RateLimitExceededError) as info:
        limiter.reserve("inv", timeout=5.0)

    assert info.value.retry_after == pytest.approx(60.0)
    assert info.value.category.value == "RATE_LIMIT"
    assert clock.sleeps == []


def test_multiple_rules_all_apply() -> None:
    """Выполняются все правила: секундное и суточное."""
    clock = Clock()
    limiter = make({"b": (RateLimitRule(5, 1.0), RateLimitRule(6, 100.0))}, clock)
    limiter.reserve("b", 5)
    clock.now += 2.0  # секундное окно освободилось, суточное — нет
    limiter.reserve("b", 1)
    with pytest.raises(RateLimitExceededError) as info:
        limiter.reserve("b", 1, timeout=1.0)
    assert info.value.retry_after == pytest.approx(98.0)


def test_unknown_bucket_uses_default_and_invalid_cost() -> None:
    clock = Clock()
    limiter = make({}, clock)
    assert limiter.rules_for("whatever") == limiter.rules_for("default")
    with pytest.raises(ValueError):
        limiter.reserve("whatever", 0)
    with pytest.raises(ValueError):
        limiter.reserve("whatever", 10_000)


def test_release_refunds_unused_calls() -> None:
    """Неиспользованный остаток возвращается и снова доступен другим операциям."""
    clock = Clock()
    limiter = make({"inv": (RateLimitRule(4, 60.0),)}, clock)
    with limiter.reserve("inv", 4) as reservation:
        reservation.consume(1)
        assert limiter.used("inv", 60.0) == 4
    assert limiter.used("inv", 60.0) == 1
    limiter.reserve("inv", 3, timeout=0)  # возвращённые слоты доступны
    reservation.release()  # идемпотентно
    assert limiter.used("inv", 60.0) == 4


def test_consume_beyond_reservation_raises() -> None:
    limiter = make({"inv": (RateLimitRule(4, 60.0),)}, Clock())
    reservation = limiter.reserve("inv", 2)
    reservation.consume(2)
    with pytest.raises(RateLimitExceededError):
        reservation.consume(1)
    reservation.release()
    with pytest.raises(RateLimitExceededError):
        reservation.consume(1)


def test_penalize_blocks_bucket_after_429() -> None:
    clock = Clock()
    limiter = make({"inv": (RateLimitRule(10, 1.0),)}, clock)
    limiter.penalize("inv", 30.0)
    limiter.penalize("inv", 5.0)  # меньший штраф не сокращает больший
    limiter.reserve("inv")
    assert clock.sleeps == [pytest.approx(30.0)]


def test_concurrent_reserve_never_oversubscribes() -> None:
    """TOCTOU: 40 потоков одновременно резервируют по 1 при лимите 7 — успешных ровно 7."""
    clock = Clock()
    limiter = make({"inv": (RateLimitRule(7, 3600.0),)}, clock)
    successes: list[int] = []
    failures: list[int] = []
    lock = threading.Lock()
    barrier = threading.Barrier(40)

    def worker(index: int) -> None:
        barrier.wait()
        try:
            limiter.reserve("inv", 1, timeout=0)
        except RateLimitExceededError:
            with lock:
                failures.append(index)
        else:
            with lock:
                successes.append(index)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(40)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert len(successes) == 7
    assert len(failures) == 33
    assert limiter.used("inv", 3600.0) == 7
