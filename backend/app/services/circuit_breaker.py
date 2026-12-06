"""Простой circuit breaker для внешних провайдеров."""

from __future__ import annotations

from dataclasses import dataclass
import time


@dataclass
class CircuitBreaker:
    """Размыкает цепь после серии ошибок на период cooldown."""

    failure_threshold: int = 5
    cooldown_seconds: float = 30.0
    failure_count: int = 0
    opened_until: float = 0.0

    def allow(self) -> bool:
        """Разрешает вызов, если цепь закрыта или истёк cooldown."""
        now = time.monotonic()
        if self.opened_until and now < self.opened_until:
            return False
        if self.opened_until and now >= self.opened_until:
            self.opened_until = 0.0
            self.failure_count = 0
        return True

    def record_success(self) -> None:
        """Сбрасывает счётчик ошибок после успешного вызова."""
        self.failure_count = 0
        self.opened_until = 0.0

    def record_failure(self) -> None:
        """Учитывает ошибку и при пороге открывает цепь."""
        self.failure_count += 1
        if self.failure_count >= self.failure_threshold:
            self.opened_until = time.monotonic() + self.cooldown_seconds
