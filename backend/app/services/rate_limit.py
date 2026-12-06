"""Redis rate limiting / cooldown для исходящих вызовов."""

from __future__ import annotations

from redis import Redis

from app.config import Settings


class RedisRateLimiter:
    """Скользящее ограничение числа вызовов по ключу."""

    def __init__(self, settings: Settings, redis_client: Redis | None = None) -> None:
        self._settings = settings
        self._redis = redis_client or Redis.from_url(settings.redis_url, decode_responses=True)

    def allow(self, key: str, *, limit: int, window_seconds: int) -> bool:
        """Возвращает True, если лимит не превышен; иначе False."""
        redis_key = f"ratelimit:{key}"
        count = self._redis.incr(redis_key)
        if count == 1:
            self._redis.expire(redis_key, window_seconds)
        return int(count) <= limit
