"""Текстовый роутер с приоритетной цепочкой моделей (Gemini + OpenRouter) и cooldown-откатом."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
import json
import logging
import threading
import time
from types import TracebackType
from typing import Any, Literal, Self

import httpx

from app.providers import openrouter as openrouter_mod
from app.providers.openrouter import _extract_json_object
from app.providers.usage import AIUsageInfo, extract_gemini_usage
from app.providers.vlm.resilience import (
    ModelCooldownTracker,
    OpenRouterFreeModelDiscovery,
    _derive_openrouter_models_url,
    _parse_retry_after,
)
from app.providers.vlm.router import ModelCandidate, parse_vlm_model_priority

logger = logging.getLogger(__name__)


class ProviderCycleExhausted(ValueError):
    """Все доступные текстовые модели недоступны в текущем цикле."""


_provider_slots_lock = threading.Lock()
_provider_local_slots: list[threading.Lock] = []


def _local_provider_slot(index: int) -> threading.Lock:
    """Возвращает локальный слот-семафор (in-memory fallback при недоступном Redis)."""
    with _provider_slots_lock:
        while len(_provider_local_slots) < 2:
            _provider_local_slots.append(threading.Lock())
        return _provider_local_slots[index]


def _acquire_redis_slot(redis_url: str) -> Any | None:
    """Пытается взять один из двух Redis-слотов; None, если Redis недоступен."""
    from app.services.redis_client import get_redis_client

    client = get_redis_client(redis_url, socket_connect_timeout=0.5, socket_timeout=0.5)
    for _ in range(5):
        for index in range(2):
            lock = client.lock(f"mpa:text-provider:slot:{index}", timeout=180, blocking=False)
            try:
                if lock.acquire(blocking=False):
                    return lock
            except Exception:  # noqa: BLE001
                return None
        time.sleep(0.2)
    return None


@contextmanager
def _provider_request_slot(redis_url: str | None) -> Iterator[None]:
    """Ограничивает число одновременных запросов во всех процессах двумя.

    Без Redis (или при недоступном сервере) лимит действует в пределах процесса:
    иначе unit-тесты и окружения без Redis падали бы на ConnectionError.
    """
    if not redis_url:
        yield
        return
    try:
        lock = _acquire_redis_slot(redis_url)
    except Exception as exc:  # noqa: BLE001
        logger.warning("provider_request_limit_redis_unavailable", extra={"error": str(exc)})
        lock = None
    if lock is not None:
        try:
            yield
        finally:
            try:
                lock.release()
            except Exception:  # noqa: BLE001
                pass
        return
    # In-memory fallback: держим один из двух локальных слотов.
    deadline = time.monotonic() + 1800
    while time.monotonic() < deadline:
        for index in range(2):
            slot = _local_provider_slot(index)
            if slot.acquire(blocking=False):
                try:
                    yield
                finally:
                    slot.release()
                return
        time.sleep(0.2)
    raise TimeoutError("Лимит ожидания свободного запроса к AI-модели исчерпан")


class GeminiChatProvider:
    """`ModelProvider` поверх прямого Google Gemini API (`generateContent`) со structured JSON."""

    provider_name = "gemini"

    def __init__(
        self,
        *,
        api_key: str,
        model: str = "gemini-4-hydrogen",
        base_url: str = "https://generativelanguage.googleapis.com/v1beta",
        timeout_seconds: float = 60.0,
        client: httpx.Client | None = None,
    ) -> None:
        self._api_key = api_key
        self._model = model
        self._base_url = base_url.rstrip("/")
        self._owns_client = client is None
        self._client = client or httpx.Client(timeout=timeout_seconds)
        self.last_usage: AIUsageInfo | None = None

    def close(self) -> None:
        """Закрывает внутренний HTTP-клиент, если он был создан самим провайдером."""
        if self._owns_client:
            self._client.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.close()

    def generate_structured(self, *, prompt: str, schema_name: str, payload: dict[str, Any]) -> dict[str, Any]:
        """Запрашивает у Gemini JSON по схеме `schema_name` и возвращает распарсенный объект."""
        body = {
            "systemInstruction": {
                "parts": [{"text": f"{prompt}\nОтветь одним JSON-объектом по схеме {schema_name} без пояснений."}]
            },
            "contents": [
                {
                    "role": "user",
                    "parts": [{"text": json.dumps(payload, ensure_ascii=False)}],
                }
            ],
            "generationConfig": {
                "temperature": 0.2,
                "responseMimeType": "application/json",
            },
        }
        response = self._client.post(
            f"{self._base_url}/models/{self._model}:generateContent",
            headers={
                "x-goog-api-key": self._api_key,
                "Content-Type": "application/json",
            },
            json=body,
        )
        response.raise_for_status()
        data = response.json()
        self.last_usage = extract_gemini_usage(data, provider=self.provider_name, model_id=self._model)
        try:
            parts = data["candidates"][0]["content"]["parts"]
        except (KeyError, IndexError, TypeError) as exc:
            logger.warning("Неожиданный ответ Gemini (%s): %s", self._model, type(data).__name__)
            raise ValueError("Некорректный ответ Gemini") from exc
        if not isinstance(parts, list):
            raise ValueError("Некорректный формат parts в ответе Gemini")
        content = "".join(
            part.get("text", "") for part in parts if isinstance(part, dict) and isinstance(part.get("text"), str)
        ).strip()
        if not content:
            raise ValueError(f"Пустой ответ Gemini ({self._model})")
        return _extract_json_object(content)


class ResilientTextRouter:
    """Текстовый `ModelProvider` с обходом кандидатов `VLM_MODEL_PRIORITY` и cooldown при сбоях."""

    provider_name = "router"

    def __init__(
        self,
        *,
        gemini_api_key: str = "",
        gemini_base_url: str = "https://generativelanguage.googleapis.com/v1beta",
        openrouter_api_key: str = "",
        openrouter_url: str = "https://openrouter.ai/api/v1/chat/completions",
        model_priority: str = "",
        openrouter_fallback_model: str = "",
        discover_free: bool = False,
        discover_free_limit: int = 3,
        auto_free_fallback: bool = False,
        auto_free_attempts: int = 1,
        models_cache_seconds: int = 900,
        models_redis_url: str | None = None,
        default_tier: Literal["standard", "heavy"] = "standard",
        timeout_seconds: float = 60.0,
        free_timeout_seconds: float | None = None,
        cooldown_seconds: float = 30.0,
        timeout_cooldown_seconds: float = 90.0,
        max_cooldown_seconds: float = 300.0,
        client: httpx.Client | None = None,
        openrouter_cls: type[Any] | None = None,
        request_limit_redis_url: str | None = None,
    ) -> None:
        self._gemini_key = gemini_api_key.strip()
        self._gemini_base_url = gemini_base_url
        self._openrouter_key = openrouter_api_key.strip()
        self._openrouter_url = openrouter_url
        self._discover_free = discover_free
        self._discover_free_limit = max(0, discover_free_limit)
        self._auto_free_fallback = auto_free_fallback
        self._auto_free_attempts = max(0, auto_free_attempts)
        self._default_tier: Literal["standard", "heavy"] = default_tier
        self._timeout_seconds = timeout_seconds
        self._free_timeout_seconds = free_timeout_seconds if free_timeout_seconds is not None else timeout_seconds
        self._external_client = client
        self._request_limit_redis_url = request_limit_redis_url
        self._openrouter_cls = openrouter_cls or openrouter_mod.OpenRouterChatProvider
        self._discovery = (
            OpenRouterFreeModelDiscovery(
                api_key=self._openrouter_key,
                models_url=_derive_openrouter_models_url(self._openrouter_url),
                cache_seconds=models_cache_seconds,
                client=client,
                require_vision=False,
                models_redis_url=models_redis_url,
            )
            if self._openrouter_key and self._discover_free
            else None
        )

        candidates: list[ModelCandidate] = []
        seen: set[str] = set()
        for item in parse_vlm_model_priority(model_priority):
            if item.provider == "gemini" and not self._gemini_key:
                continue
            if item.provider == "openrouter" and not self._openrouter_key:
                continue
            if item.key not in seen:
                seen.add(item.key)
                candidates.append(item)

        fallback_model = openrouter_fallback_model.strip()
        if fallback_model and self._openrouter_key:
            fallback_item = ModelCandidate(provider="openrouter", model=fallback_model)
            if fallback_item.key not in seen:
                seen.add(fallback_item.key)
                candidates.append(fallback_item)

        self._candidates = candidates
        self.cooldowns = ModelCooldownTracker(
            cooldown_seconds=cooldown_seconds,
            timeout_cooldown_seconds=timeout_cooldown_seconds,
            max_cooldown_seconds=max_cooldown_seconds,
        )
        self._state_lock = threading.Lock()
        self._auto_free_used = 0
        self.last_provider_used: str | None = None
        self.last_model_used: str | None = None
        self.last_usage: AIUsageInfo | None = None
        self._usage_log: list[AIUsageInfo] = []

    def drain_usage(self) -> list[AIUsageInfo]:
        """Потокобезопасно возвращает и очищает накопленный расход токенов/стоимости."""
        with self._state_lock:
            items = list(self._usage_log)
            self._usage_log.clear()
            return items

    @property
    def has_candidates(self) -> bool:
        """Есть ли хотя бы один доступный кандидат с настроенным API-ключом."""
        return bool(self._candidates) or (
            bool(self._openrouter_key) and (self._discover_free or self._auto_free_fallback)
        )

    def build_candidates(self, *, tier: Literal["standard", "heavy"] | None = None) -> list[ModelCandidate]:
        """Возвращает кандидатов: TEXT/VLM_MODEL_PRIORITY, затем discovery (cap), затем auto-free."""
        effective_tier = tier or self._default_tier
        candidates = list(self._candidates)
        seen = {item.key for item in candidates}
        if self._discovery is not None:
            added = 0
            for model_id in self._discovery.list_free_vision_models():
                if self._discover_free_limit and added >= self._discover_free_limit:
                    break
                item = ModelCandidate(provider="openrouter", model=model_id)
                if item.key in seen:
                    continue
                seen.add(item.key)
                candidates.append(item)
                added += 1
        with self._state_lock:
            auto_left = self._auto_free_attempts - self._auto_free_used
        if self._openrouter_key and self._auto_free_fallback and auto_left > 0:
            auto_item = ModelCandidate(provider="openrouter", model="openrouter/free")
            if auto_item.key not in seen:
                candidates.append(auto_item)
        if effective_tier == "heavy":
            paid = [item for item in candidates if not item.is_free]
            if paid:
                free = [item for item in candidates if item.is_free]
                return [*paid, *free]
        return candidates

    def close(self) -> None:
        """Закрывает discovery-клиент при наличии."""
        if self._discovery is not None:
            self._discovery.close()

    def _call_candidate(
        self,
        candidate: ModelCandidate,
        *,
        client: httpx.Client,
        prompt: str,
        schema_name: str,
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        timeout = self._free_timeout_seconds if candidate.is_free else self._timeout_seconds
        if candidate.provider == "gemini":
            provider = GeminiChatProvider(
                api_key=self._gemini_key,
                model=candidate.model,
                base_url=self._gemini_base_url,
                timeout_seconds=timeout,
                client=client,
            )
            result = provider.generate_structured(prompt=prompt, schema_name=schema_name, payload=payload)
            with self._state_lock:
                self.last_usage = provider.last_usage
                if provider.last_usage is not None:
                    self._usage_log.append(provider.last_usage)
            return result
        or_provider = self._openrouter_cls(
            api_key=self._openrouter_key,
            model=candidate.model,
            url=self._openrouter_url,
            timeout_seconds=timeout,
            client=client,
        )
        result = or_provider.generate_structured(prompt=prompt, schema_name=schema_name, payload=payload)
        usage = getattr(or_provider, "last_usage", None)
        with self._state_lock:
            self.last_usage = usage
            if isinstance(usage, AIUsageInfo):
                self._usage_log.append(usage)
        return result

    def _record_failure(self, candidate: ModelCandidate, exc: Exception) -> None:
        is_timeout = isinstance(exc, httpx.TimeoutException)
        retry_after = _parse_retry_after(exc.response) if isinstance(exc, httpx.HTTPStatusError) else None
        self.cooldowns.mark_failed(candidate.key, is_timeout=is_timeout, retry_after=retry_after)
        if candidate.model == "openrouter/free":
            with self._state_lock:
                self._auto_free_used += 1

    def _try_candidate(
        self,
        candidate: ModelCandidate,
        *,
        client: httpx.Client,
        prompt: str,
        schema_name: str,
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        with _provider_request_slot(self._request_limit_redis_url):
            result = self._call_candidate(
                candidate,
                client=client,
                prompt=prompt,
                schema_name=schema_name,
                payload=payload,
            )
        self.cooldowns.mark_success(candidate.key)
        with self._state_lock:
            self.last_provider_used = candidate.provider
            self.last_model_used = candidate.model
        return result

    def _run_with_client(
        self,
        client: httpx.Client,
        *,
        prompt: str,
        schema_name: str,
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        candidates = self.build_candidates()
        has_paid = any(not c.is_free for c in candidates)
        escalate_to_paid = False
        last_exc: Exception | None = None
        tried_any = False

        for candidate in candidates:
            if escalate_to_paid and candidate.is_free:
                continue
            # Free после сбоя не half-open в этом проходе; новый круг — на resume (новый роутер).
            if not self.cooldowns.try_acquire_probe(candidate.key):
                continue
            tried_any = True
            settled = False
            try:
                result = self._try_candidate(
                    candidate,
                    client=client,
                    prompt=prompt,
                    schema_name=schema_name,
                    payload=payload,
                )
                settled = True
                return result
            except (httpx.HTTPError, ValueError) as exc:
                last_exc = exc
                self._record_failure(candidate, exc)
                settled = True
                if isinstance(exc, ValueError) and candidate.is_free and has_paid:
                    escalate_to_paid = True
                    logger.warning(
                        "LLM %s вернула некорректный JSON (%s), эскалирую в платный слой (heavy)",
                        candidate.key,
                        exc,
                    )
                else:
                    logger.warning("LLM %s завершилась ошибкой (%s), переключаюсь дальше", candidate.key, exc)
            finally:
                if not settled:
                    self.cooldowns.release_probe(candidate.key)

        if not tried_any:
            raise ProviderCycleExhausted(
                "Все модели временно недоступны; повторный запрос требует решения пользователя"
            )
        raise ProviderCycleExhausted("Все модели завершились ошибкой в текущем цикле") from last_exc

    def generate_structured(
        self,
        *,
        prompt: str,
        schema_name: str,
        payload: dict[str, Any],
        budget_reserve_fn: Callable[[Any], None] | None = None,
        timeout_budget_s: float | None = None,
    ) -> dict[str, Any]:
        """Пробует модели по приоритету; при передаче budget_reserve_fn использует ModelRing."""
        if not self._candidates:
            raise ValueError("Нет доступных текстовых провайдеров")
        if budget_reserve_fn is not None:
            return self.generate_structured_via_ring(
                prompt=prompt,
                schema_name=schema_name,
                payload=payload,
                budget_reserve_fn=budget_reserve_fn,
                timeout_budget_s=timeout_budget_s,
            )
        if self._external_client is not None:
            return self._run_with_client(
                self._external_client,
                prompt=prompt,
                schema_name=schema_name,
                payload=payload,
            )
        with httpx.Client(timeout=self._timeout_seconds) as client:
            return self._run_with_client(client, prompt=prompt, schema_name=schema_name, payload=payload)

    def generate_structured_via_ring(
        self,
        *,
        prompt: str,
        schema_name: str,
        payload: dict[str, Any],
        budget_reserve_fn: Callable[[Any], None] | None = None,
        timeout_budget_s: float | None = None,
    ) -> dict[str, Any]:
        """Выполняет структурированный LLM-вызов через ModelRing с health-state, cooldown и ai_budget."""
        if not self._candidates:
            raise ValueError("Нет доступных текстовых провайдеров")
        ring = self.build_model_ring()
        candidates_by_key = {f"{c.provider}/{c.model}": c for c in self._candidates}

        def _invoke(client: httpx.Client) -> dict[str, Any]:
            def _call_slot(slot: Any) -> dict[str, Any]:
                candidate = candidates_by_key[slot.full_name]
                return self._call_candidate(
                    candidate,
                    client=client,
                    prompt=prompt,
                    schema_name=schema_name,
                    payload=payload,
                )

            ring_result = ring.execute(
                _call_slot,
                budget_reserve_fn=budget_reserve_fn,
                timeout_budget_s=timeout_budget_s,
            )
            result: dict[str, Any] = ring_result.value
            return result

        if self._external_client is not None:
            return _invoke(self._external_client)
        with httpx.Client(timeout=self._timeout_seconds) as client:
            return _invoke(client)

    def build_model_ring(self, *, cooldown_s: float = 60.0) -> Any:
        """Строит ModelRing из сконфигурированных кандидатов роутера."""
        from decimal import Decimal

        from app.providers.model_ring import ModelRing, ModelSlot

        slots = [
            ModelSlot(
                provider=c.provider,
                model_id=c.model,
                estimated_cost=Decimal("0") if c.is_free else Decimal("0.01"),
            )
            for c in self._candidates
        ]
        return ModelRing(slots, cooldown_s=cooldown_s)
