"""Механизмы отказоустойчивости VLM: discovery бесплатных моделей, cooldown с half-open пробой и AIMD."""

from __future__ import annotations

import json
import logging
import math
import threading
import time
from typing import Any

import httpx

logger = logging.getLogger(__name__)


def _parse_retry_after(response: httpx.Response) -> float | None:
    """Извлекает числовую задержку из заголовка Retry-After, если он задан."""
    raw = response.headers.get("Retry-After")
    if not raw:
        return None
    try:
        seconds = float(raw.strip())
    except ValueError:
        return None
    return max(1.0, min(seconds, 120.0))


def _derive_openrouter_models_url(chat_completions_url: str) -> str:
    """Преобразует URL chat/completions OpenRouter в URL списка моделей."""
    stripped = chat_completions_url.rstrip("/")
    suffix = "/chat/completions"
    if stripped.endswith(suffix):
        return f"{stripped[: -len(suffix)]}/models"
    return f"{stripped}/models"


class OpenRouterFreeModelDiscovery:
    """Кэшированный поиск бесплатных vision-моделей OpenRouter через GET /models."""

    def __init__(
        self,
        *,
        api_key: str,
        models_url: str = "https://openrouter.ai/api/v1/models",
        cache_seconds: int = 900,
        timeout_seconds: float = 15.0,
        client: httpx.Client | None = None,
        require_vision: bool = True,
        models_redis_url: str | None = None,
    ) -> None:
        self._api_key = api_key
        self._models_url = models_url
        self._cache_seconds = cache_seconds
        self._owns_client = client is None
        self._client = client or httpx.Client(timeout=timeout_seconds)
        self._require_vision = require_vision
        self._lock = threading.Lock()
        self._cached_models: list[str] = []
        self._cached_at: float | None = None
        self._redis = None
        self._redis_key = f"mpa:vlm:openrouter_free_models:{models_url}:vision={1 if require_vision else 0}"
        if models_redis_url:
            try:
                from app.services.redis_client import get_redis_client

                self._redis = get_redis_client(models_redis_url, socket_connect_timeout=0.5, socket_timeout=0.5)
            except Exception:  # noqa: BLE001
                self._redis = None

    def close(self) -> None:
        """Закрывает внутренний HTTP-клиент при наличии."""
        if self._owns_client:
            self._client.close()

    @staticmethod
    def _is_free_vision_model(entry: Any, *, require_vision: bool = True) -> bool:
        if not isinstance(entry, dict):
            return False
        model_id = str(entry.get("id") or "").strip()
        if not model_id or model_id == "openrouter/free":
            return False
        arch = entry.get("architecture") or {}
        if require_vision:
            modalities = arch.get("input_modalities") or []
            if not isinstance(modalities, list) or "image" not in modalities:
                return False
        output_modalities = arch.get("output_modalities")
        if isinstance(output_modalities, list) and "text" not in output_modalities:
            return False
        pricing = entry.get("pricing") or {}
        prompt_price = str(pricing.get("prompt") or "").strip()
        completion_price = str(pricing.get("completion") or "").strip()
        return prompt_price in {"0", "0.0"} and completion_price in {"0", "0.0"}

    def _fresh_cache(self, now: float, *, force_refresh: bool) -> list[str] | None:
        """Возвращает свежий in-memory кэш или None."""
        with self._lock:
            if not force_refresh and self._cached_at is not None and now - self._cached_at < self._cache_seconds:
                return list(self._cached_models)
        return None

    def _read_redis_cache(self, now: float) -> list[str] | None:
        """Читает список моделей из Redis-кэша; при отсутствии/ошибке — None."""
        if self._redis is None:
            return None
        try:
            raw = self._redis.get(self._redis_key)
            if not raw:
                return None
            payload = json.loads(raw)
            if not isinstance(payload, list):
                return None
            models = [str(item) for item in payload]
            with self._lock:
                self._cached_models = models
                self._cached_at = now
            return list(models)
        except Exception:  # noqa: BLE001
            return None

    def _fetch_discovered_models(self, now: float) -> None:
        """Запрашивает список моделей у OpenRouter и обновляет кэш (in-memory + Redis)."""
        try:
            response = self._client.get(
                self._models_url,
                headers={"Authorization": f"Bearer {self._api_key}"},
            )
            response.raise_for_status()
            payload = response.json()
        except Exception as exc:  # noqa: BLE001
            logger.warning("Не удалось получить список VLM OpenRouter (%s): %s", self._models_url, exc)
            return
        raw_data = payload.get("data") or []
        discovered: list[str] = []
        seen: set[str] = set()
        for item in raw_data:
            if not self._is_free_vision_model(item, require_vision=self._require_vision):
                continue
            model_id = str(item["id"]).strip()
            if model_id not in seen:
                seen.add(model_id)
                discovered.append(model_id)
        self._cached_models = discovered
        self._cached_at = now
        if self._redis is not None and discovered:
            try:
                self._redis.set(self._redis_key, json.dumps(discovered), ex=self._cache_seconds)
            except Exception:  # noqa: BLE001
                pass

    def list_free_vision_models(self, *, force_refresh: bool = False) -> list[str]:
        """Возвращает отфильтрованный список бесплатных vision-моделей с кэшированием по TTL."""
        now = time.monotonic()
        cached = self._fresh_cache(now, force_refresh=force_refresh)
        if cached is not None:
            return cached
        if not force_refresh:
            redis_cached = self._read_redis_cache(now)
            if redis_cached is not None:
                return redis_cached
        with self._lock:
            if not force_refresh and self._cached_at is not None and now - self._cached_at < self._cache_seconds:
                return list(self._cached_models)
            self._fetch_discovered_models(now)
            return list(self._cached_models)


class ModelCooldownTracker:
    """Трекер охлаждения моделей с прогрессивным backoff и single-flight half-open пробой."""

    def __init__(
        self,
        *,
        cooldown_seconds: float = 30.0,
        timeout_cooldown_seconds: float = 90.0,
        max_cooldown_seconds: float = 300.0,
    ) -> None:
        self._cooldown_seconds = cooldown_seconds
        self._timeout_cooldown_seconds = timeout_cooldown_seconds
        self._max_cooldown_seconds = max(cooldown_seconds, timeout_cooldown_seconds, max_cooldown_seconds)
        self._lock = threading.Lock()
        self._until: dict[str, float] = {}
        self._fail_counts: dict[str, int] = {}
        self._probing: set[str] = set()

    def mark_failed(
        self,
        key: str,
        *,
        is_timeout: bool = False,
        retry_after: float | None = None,
    ) -> float:
        """Отправляет модель в прогрессивный cooldown и сбрасывает статус half-open пробы."""
        now = time.monotonic()
        with self._lock:
            fails = self._fail_counts.get(key, 0) + 1
            self._fail_counts[key] = fails
            self._probing.discard(key)
            if retry_after is not None:
                delay = retry_after
            else:
                base = self._timeout_cooldown_seconds if is_timeout else self._cooldown_seconds
                delay = min(base * (2 ** (fails - 1)), self._max_cooldown_seconds)
            self._until[key] = max(self._until.get(key, 0.0), now + delay)
        return delay

    def mark_success(self, key: str) -> None:
        """Восстанавливает модель после успешного ответа или удачной half-open пробы."""
        with self._lock:
            self._until.pop(key, None)
            self._fail_counts.pop(key, None)
            self._probing.discard(key)

    def try_acquire_probe(self, key: str) -> bool:
        """Разрешает обращение: здоровой — всегда; после cooldown — 1 half-open поток."""
        now = time.monotonic()
        with self._lock:
            if self._fail_counts.get(key, 0) == 0:
                return True
            deadline = self._until.get(key, 0.0)
            if now < deadline:
                return False
            if key in self._probing:
                return False
            self._probing.add(key)
            return True

    def release_probe(self, key: str) -> None:
        """Снимает блокировку half-open пробы, если попытка завершилась без mark_success/mark_failed."""
        with self._lock:
            self._probing.discard(key)

    def remaining(self, key: str) -> float:
        """Возвращает оставшееся время cooldown в секундах (0, если модель готова к пробе)."""
        now = time.monotonic()
        with self._lock:
            deadline = self._until.get(key)
            if deadline is None:
                return 0.0
            left = deadline - now
            if left <= 0:
                self._until.pop(key, None)
                return 0.0
            return left

    def is_cooling_down(self, key: str) -> bool:
        """Проверяет, находится ли модель сейчас в cooldown."""
        return self.remaining(key) > 0.0


class AIMDThrottle:
    """Адаптивное управление параллельностью (AIMD): сужение после 429, рост после серии успехов."""

    def __init__(
        self,
        *,
        max_concurrency: int = 3,
        min_concurrency: int = 1,
        increase_after_successes: int = 5,
    ) -> None:
        self._max = max(1, max_concurrency)
        self._min = max(1, min(min_concurrency, self._max))
        self._increase_after = max(1, increase_after_successes)
        self._limit = float(self._max)
        self._success_streak = 0
        self._lock = threading.Lock()

    @property
    def current_limit(self) -> int:
        """Текущее целое ограничение параллельных запросов."""
        with self._lock:
            return max(self._min, math.floor(self._limit))

    def record_rate_limited(self) -> int:
        """Снижает лимит вдвое (не ниже минимума) при получении 429."""
        with self._lock:
            self._limit = max(float(self._min), self._limit * 0.5)
            self._success_streak = 0
            return max(self._min, math.floor(self._limit))

    def record_success(self) -> int:
        """Учитывает успех; после серии успехов повышает лимит на 1."""
        with self._lock:
            self._success_streak += 1
            if self._success_streak >= self._increase_after:
                self._limit = min(float(self._max), self._limit + 1.0)
                self._success_streak = 0
            return max(self._min, math.floor(self._limit))
