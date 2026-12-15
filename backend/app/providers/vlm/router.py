"""Мультипровайдерный VLM-роутер с приоритетной цепочкой и возвратом к старшим моделям."""

from __future__ import annotations

from dataclasses import dataclass
import logging
import threading
from types import TracebackType
from typing import Any, Literal, Self

import httpx

from app.providers.usage import AIUsageInfo
from app.providers.vlm.clients import GeminiVisionProvider, OpenRouterVisionProvider
from app.providers.vlm.resilience import (
    AIMDThrottle,
    ModelCooldownTracker,
    OpenRouterFreeModelDiscovery,
    _derive_openrouter_models_url,
    _parse_retry_after,
)

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class ModelCandidate:
    """Кандидат маршрутизации VLM."""

    provider: str
    model: str

    @property
    def key(self) -> str:
        return f"{self.provider}:{self.model}"

    @property
    def is_free(self) -> bool:
        """Признак бесплатной модели OpenRouter (`:free` или `openrouter/free`)."""
        return self.model.endswith(":free") or self.model == "openrouter/free"


def parse_vlm_model_priority(raw: str) -> list[ModelCandidate]:
    """Разбирает строку приоритета формата `provider:model,...` в упорядоченный список кандидатов."""
    candidates: list[ModelCandidate] = []
    seen: set[str] = set()
    for token in raw.split(","):
        part = token.strip()
        if not part:
            continue
        if ":" in part:
            provider, model = part.split(":", 1)
            provider = provider.strip().lower()
            model = model.strip()
        else:
            provider, model = "openrouter", part
        if not model or provider not in {"gemini", "openrouter"}:
            continue
        candidate = ModelCandidate(provider=provider, model=model)
        if candidate.key not in seen:
            seen.add(candidate.key)
            candidates.append(candidate)
    return candidates


class ResilientVisionRouter:
    """Мультипровайдерный VLM-роутер (Gemini + OpenRouter + discovery free + cooldown)."""

    def __init__(
        self,
        *,
        gemini_api_key: str = "",
        gemini_base_url: str = "https://generativelanguage.googleapis.com/v1beta",
        openrouter_api_key: str = "",
        openrouter_url: str = "https://openrouter.ai/api/v1/chat/completions",
        model_priority: str = "",
        discover_free: bool = True,
        discover_free_limit: int = 3,
        auto_free_fallback: bool = True,
        auto_free_attempts: int = 1,
        models_cache_seconds: int = 900,
        models_redis_url: str | None = None,
        timeout_seconds: float = 60.0,
        free_timeout_seconds: float | None = None,
        cooldown_seconds: float = 30.0,
        timeout_cooldown_seconds: float = 90.0,
        max_cooldown_seconds: float = 300.0,
        max_concurrency: int = 3,
        gemini_provider: GeminiVisionProvider | None = None,
        openrouter_provider: OpenRouterVisionProvider | None = None,
        discovery: OpenRouterFreeModelDiscovery | None = None,
    ) -> None:
        self._gemini_key = gemini_api_key.strip()
        self._openrouter_key = openrouter_api_key.strip()
        self._priority_candidates = parse_vlm_model_priority(model_priority)
        self._discover_free = discover_free
        self._discover_free_limit = max(0, discover_free_limit)
        self._auto_free_fallback = auto_free_fallback
        self._auto_free_attempts = max(0, auto_free_attempts)
        self._timeout_seconds = timeout_seconds
        self._free_timeout_seconds = free_timeout_seconds if free_timeout_seconds is not None else timeout_seconds
        self._owns_gemini = gemini_provider is None and bool(self._gemini_key)
        self._owns_openrouter = openrouter_provider is None and bool(self._openrouter_key)
        self._owns_discovery = discovery is None and bool(self._openrouter_key) and discover_free

        self._gemini = gemini_provider or (
            GeminiVisionProvider(
                api_key=self._gemini_key,
                base_url=gemini_base_url,
                timeout_seconds=timeout_seconds,
            )
            if self._gemini_key
            else None
        )
        self._openrouter = openrouter_provider or (
            OpenRouterVisionProvider(
                api_key=self._openrouter_key,
                primary_model="openrouter/free",
                url=openrouter_url,
                timeout_seconds=timeout_seconds,
            )
            if self._openrouter_key
            else None
        )
        self._discovery = discovery or (
            OpenRouterFreeModelDiscovery(
                api_key=self._openrouter_key,
                models_url=_derive_openrouter_models_url(openrouter_url),
                cache_seconds=models_cache_seconds,
                models_redis_url=models_redis_url,
            )
            if self._openrouter_key and discover_free
            else None
        )
        self.cooldowns = ModelCooldownTracker(
            cooldown_seconds=cooldown_seconds,
            timeout_cooldown_seconds=timeout_cooldown_seconds,
            max_cooldown_seconds=max_cooldown_seconds,
        )
        self.throttle = AIMDThrottle(max_concurrency=max_concurrency)
        self.last_provider_used: str | None = None
        self.last_model_used: str | None = None
        self.last_usage: AIUsageInfo | None = None
        self._state_lock = threading.Lock()
        self._auto_free_used = 0
        self._cycle_exhausted = False
        self._thread_local = threading.local()

    @property
    def last_image_regions(self) -> list[dict[str, Any]]:
        """Регионы изображений последнего успешного VLM-вызова в текущем потоке."""
        return list(getattr(self._thread_local, "image_regions", []) or [])

    @property
    def provider_name(self) -> str:
        """Возвращает имя последнего сработавшего провайдера либо доступного основного."""
        with self._state_lock:
            if self.last_provider_used:
                return self.last_provider_used
        if self._gemini is not None:
            return "gemini"
        return "openrouter"

    def close(self) -> None:
        """Освобождает внутренние HTTP-клиенты провайдеров и discovery."""
        if self._owns_gemini and self._gemini is not None:
            self._gemini.close()
        if self._owns_openrouter and self._openrouter is not None:
            self._openrouter.close()
        if self._owns_discovery and self._discovery is not None:
            self._discovery.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.close()

    def build_candidates(self, *, tier: Literal["standard", "heavy"] = "standard") -> list[ModelCandidate]:
        """Собирает итоговый приоритетный список доступных моделей для текущего запроса."""
        candidates: list[ModelCandidate] = []
        seen: set[str] = set()

        def _append(provider: str, model: str) -> None:
            if provider == "gemini" and self._gemini is None:
                return
            if provider == "openrouter" and self._openrouter is None:
                return
            item = ModelCandidate(provider=provider, model=model)
            if item.key not in seen:
                seen.add(item.key)
                candidates.append(item)

        for item in self._priority_candidates:
            _append(item.provider, item.model)

        if self._discovery is not None:
            added = 0
            for model_id in self._discovery.list_free_vision_models():
                if self._discover_free_limit and added >= self._discover_free_limit:
                    break
                before = len(candidates)
                _append("openrouter", model_id)
                if len(candidates) > before:
                    added += 1

        with self._state_lock:
            auto_left = self._auto_free_attempts - self._auto_free_used
        if self._auto_free_fallback and auto_left > 0:
            _append("openrouter", "openrouter/free")

        if tier == "heavy":
            paid = [item for item in candidates if not item.is_free]
            if paid:
                free = [item for item in candidates if item.is_free]
                return [*paid, *free]

        return candidates

    def _call_candidate(
        self,
        candidate: ModelCandidate,
        *,
        image_bytes: bytes,
        mime_type: str,
        filename: str | None,
        page_number: int | None,
    ) -> list[dict[str, Any]]:
        timeout = self._free_timeout_seconds if candidate.is_free else self._timeout_seconds
        if candidate.provider == "gemini":
            assert self._gemini is not None
            products = self._gemini.extract_products_from_image(
                image_bytes,
                mime_type=mime_type,
                filename=filename,
                page_number=page_number,
                model_override=candidate.model,
                timeout_seconds=timeout,
            )
            with self._state_lock:
                self.last_usage = getattr(self._gemini, "last_usage", None)
            self._thread_local.image_regions = list(getattr(self._gemini, "last_image_regions", []) or [])
            return products
        assert self._openrouter is not None
        products = self._openrouter.extract_products_from_image(
            image_bytes,
            mime_type=mime_type,
            filename=filename,
            page_number=page_number,
            model_override=candidate.model,
            timeout_seconds=timeout,
        )
        with self._state_lock:
            self.last_usage = getattr(self._openrouter, "last_usage", None)
        self._thread_local.image_regions = list(getattr(self._openrouter, "last_image_regions", []) or [])
        return products

    def _record_failure(self, candidate: ModelCandidate, exc: Exception) -> None:
        is_timeout = isinstance(exc, httpx.TimeoutException)
        retry_after: float | None = None
        if isinstance(exc, httpx.HTTPStatusError):
            if exc.response.status_code == 429:
                self.throttle.record_rate_limited()
            retry_after = _parse_retry_after(exc.response)
        self.cooldowns.mark_failed(candidate.key, is_timeout=is_timeout, retry_after=retry_after)
        if candidate.model == "openrouter/free":
            with self._state_lock:
                self._auto_free_used += 1

    def extract_products_from_image(
        self,
        image_bytes: bytes,
        *,
        mime_type: str = "image/jpeg",
        filename: str | None = None,
        page_number: int | None = None,
        tier: Literal["standard", "heavy"] = "standard",
    ) -> list[dict[str, Any]]:
        """Пробует модели по приоритету; при пустом/невалидном ответе free-модели эскалирует в heavy."""
        with self._state_lock:
            if self._cycle_exhausted:
                raise ValueError(
                    "Все VLM-модели уже исчерпаны в этом роутере; повторный запрос требует решения пользователя"
                )

        candidates = self.build_candidates(tier=tier)
        if not candidates:
            raise ValueError("Нет доступных VLM-провайдеров для обработки изображения")

        has_paid = any(not c.is_free for c in candidates)
        escalate_to_paid = False
        last_exc: Exception | None = None
        tried_any = False

        for candidate in candidates:
            if escalate_to_paid and candidate.is_free:
                continue
            # Free после сбоя не half-open: не возвращаем их в цикл, пока живёт роутер.
            if not self.cooldowns.try_acquire_probe(candidate.key, allow_half_open=not candidate.is_free):
                continue
            tried_any = True
            settled = False
            try:
                products = self._call_candidate(
                    candidate,
                    image_bytes=image_bytes,
                    mime_type=mime_type,
                    filename=filename,
                    page_number=page_number,
                )
                self.cooldowns.mark_success(candidate.key)
                self.throttle.record_success()
                settled = True
                if not products and candidate.is_free and has_paid and not escalate_to_paid:
                    logger.info(
                        "VLM %s вернула пустой список товаров; эскалирую страницу в платный слой (heavy)",
                        candidate.key,
                    )
                    escalate_to_paid = True
                    continue
                with self._state_lock:
                    self.last_provider_used = candidate.provider
                    self.last_model_used = candidate.model
                return products
            except Exception as exc:  # noqa: BLE001
                last_exc = exc
                self._record_failure(candidate, exc)
                settled = True
                if isinstance(exc, ValueError) and candidate.is_free and has_paid:
                    escalate_to_paid = True
                    logger.warning(
                        "VLM %s вернула некорректный ответ (%s), эскалирую в платный слой (heavy)",
                        candidate.key,
                        exc,
                    )
                else:
                    logger.warning("VLM %s завершилась ошибкой (%s), переключаюсь дальше", candidate.key, exc)
            finally:
                if not settled:
                    self.cooldowns.release_probe(candidate.key)

        if not tried_any:
            if last_exc is None:
                return []
            raise last_exc
        with self._state_lock:
            # Полный проход с ошибками — не форсируем повторный обход на следующем вызове.
            self._cycle_exhausted = True
        if last_exc is None:
            return []
        raise last_exc
