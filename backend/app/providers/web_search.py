"""Провайдеры внешнего поиска: `TavilySearchProvider`, `SearxngSearchProvider`, `FallbackSearchProvider`."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any
from urllib.parse import urlparse

import httpx

from app.services.circuit_breaker import CircuitBreaker
from app.services.http_client import get_sync_http_client
from app.services.rate_limit import RedisRateLimiter

if TYPE_CHECKING:
    from app.config import Settings
    from app.providers.contracts import ExternalSearchProvider

logger = logging.getLogger(__name__)


def _rate_limit_allows(
    limiter: RedisRateLimiter | None,
    *,
    key: str,
    limit: int,
    window_seconds: int,
    provider_label: str,
) -> bool:
    """Проверка Redis rate limit; при недоступности Redis деградирует fail-open."""
    if limiter is None:
        return True
    try:
        allowed = limiter.allow(key, limit=limit, window_seconds=window_seconds)
    except Exception as exc:  # noqa: BLE001 — fail-open при недоступности Redis
        logger.warning("Ошибка Redis rate limiter для %s, пропускаем проверку: %s", provider_label, exc)
        return True
    if not allowed:
        logger.warning("%s search пропущен: превышен rate limit", provider_label)
    return allowed


def _to_hits(raw_results: Any, *, limit: int) -> list[dict[str, Any]]:
    """Нормализует сырую выдачу поисковика в список hit-словарей (url/title/domain/snippet)."""
    if not isinstance(raw_results, list):
        return []
    hits: list[dict[str, Any]] = []
    for item in raw_results:
        if len(hits) >= limit:
            break
        if not isinstance(item, dict):
            continue
        url = str(item.get("url") or "").strip()
        if not url:
            continue
        hits.append(
            {
                "url": url,
                "title": str(item.get("title") or "").strip(),
                "domain": urlparse(url).hostname or "",
                "snippet": str(item.get("content") or "").strip(),
            }
        )
    return hits


class NullSearchProvider:
    """Провайдер-заглушка: всегда пустая выдача (внешний поиск не настроен)."""

    provider_name = "null"

    def search(self, *, query: str, limit: int = 5) -> list[dict[str, Any]]:
        """Возвращает пустой список, не выполняя сетевых запросов."""
        return []


class TavilySearchProvider:
    """`ExternalSearchProvider` поверх Tavily Search API."""

    provider_name = "tavily"

    def __init__(
        self,
        *,
        api_key: str,
        url: str = "https://api.tavily.com/search",
        timeout_seconds: float = 10.0,
        client: httpx.Client | None = None,
        circuit_breaker: CircuitBreaker | None = None,
        rate_limiter: RedisRateLimiter | None = None,
        rate_limit_max: int = 30,
        rate_limit_window_seconds: int = 60,
    ) -> None:
        self._api_key = api_key
        self._url = url
        self._timeout_seconds = timeout_seconds
        self._uses_shared_client = client is None
        self._client = client or get_sync_http_client()
        self._circuit_breaker = circuit_breaker or CircuitBreaker()
        self._rate_limiter = rate_limiter
        self._rate_limit_max = rate_limit_max
        self._rate_limit_window_seconds = rate_limit_window_seconds

    def search(self, *, query: str, limit: int = 5) -> list[dict[str, Any]]:
        """Выполняет поиск через Tavily API и возвращает нормализованных кандидатов."""
        clean_query = query.strip()
        if not clean_query or limit <= 0:
            return []
        if not self._circuit_breaker.allow():
            logger.warning("Tavily search пропущен: circuit breaker открыт")
            return []
        if not _rate_limit_allows(
            self._rate_limiter,
            key="tavily:search",
            limit=self._rate_limit_max,
            window_seconds=self._rate_limit_window_seconds,
            provider_label="Tavily",
        ):
            return []
        post_kwargs: dict[str, Any] = {
            "headers": {"Content-Type": "application/json"},
            "json": {
                "api_key": self._api_key,
                "query": clean_query,
                "max_results": limit,
                "search_depth": "basic",
            },
        }
        if self._uses_shared_client:
            post_kwargs["timeout"] = self._timeout_seconds
        try:
            response = self._client.post(self._url, **post_kwargs)
            response.raise_for_status()
            data = response.json()
        except httpx.HTTPError, ValueError:
            self._circuit_breaker.record_failure()
            raise
        self._circuit_breaker.record_success()
        raw_results = data.get("results", [])
        if not isinstance(raw_results, list):
            logger.warning("Неожиданный формат ответа Tavily: %s", type(raw_results).__name__)
            return []
        return _to_hits(raw_results, limit=limit)


class SearxngSearchProvider:
    """`ExternalSearchProvider` поверх self-hosted SearXNG JSON API (без API-ключа и лимитов)."""

    provider_name = "searxng"

    def __init__(
        self,
        *,
        url: str = "http://searxng:8080/search",
        timeout_seconds: float = 10.0,
        client: httpx.Client | None = None,
        circuit_breaker: CircuitBreaker | None = None,
        rate_limiter: RedisRateLimiter | None = None,
        rate_limit_max: int = 60,
        rate_limit_window_seconds: int = 60,
    ) -> None:
        self._url = url
        self._timeout_seconds = timeout_seconds
        self._uses_shared_client = client is None
        self._client = client or get_sync_http_client()
        self._circuit_breaker = circuit_breaker or CircuitBreaker()
        self._rate_limiter = rate_limiter
        self._rate_limit_max = rate_limit_max
        self._rate_limit_window_seconds = rate_limit_window_seconds

    def search(self, *, query: str, limit: int = 5) -> list[dict[str, Any]]:
        """Выполняет поиск через SearXNG JSON API и возвращает нормализованных кандидатов."""
        clean_query = query.strip()
        if not clean_query or limit <= 0:
            return []
        if not self._circuit_breaker.allow():
            logger.warning("SearXNG search пропущен: circuit breaker открыт")
            return []
        if not _rate_limit_allows(
            self._rate_limiter,
            key="searxng:search",
            limit=self._rate_limit_max,
            window_seconds=self._rate_limit_window_seconds,
            provider_label="SearXNG",
        ):
            return []
        get_kwargs: dict[str, Any] = {
            "params": {"q": clean_query, "format": "json"},
            "headers": {"Accept": "application/json"},
        }
        if self._uses_shared_client:
            get_kwargs["timeout"] = self._timeout_seconds
        try:
            response = self._client.get(self._url, **get_kwargs)
            response.raise_for_status()
            data = response.json()
        except httpx.HTTPError, ValueError:
            self._circuit_breaker.record_failure()
            raise
        self._circuit_breaker.record_success()
        raw_results = data.get("results", []) if isinstance(data, dict) else []
        return _to_hits(raw_results, limit=limit)


class FallbackSearchProvider:
    """Пробует `primary` (например, Tavily) и при сбое или пустой выдаче переключается на `fallback` (SearXNG)."""

    def __init__(self, *, primary: ExternalSearchProvider, fallback: ExternalSearchProvider) -> None:
        self._primary = primary
        self._fallback = fallback
        self._primary_name = str(getattr(primary, "provider_name", type(primary).__name__))
        self._fallback_name = str(getattr(fallback, "provider_name", type(fallback).__name__))
        self.provider_name = f"{self._primary_name}->{self._fallback_name}"

    def search(self, *, query: str, limit: int = 5) -> list[dict[str, Any]]:
        try:
            results = self._primary.search(query=query, limit=limit)
            if results:
                return results
            logger.info(
                "Провайдер %s вернул пустую выдачу, переход на %s",
                self._primary_name,
                self._fallback_name,
            )
        except (httpx.HTTPError, ValueError, RuntimeError) as exc:
            logger.warning(
                "Сбой провайдера %s (%s), переход на fallback %s",
                self._primary_name,
                exc,
                self._fallback_name,
            )
        try:
            return self._fallback.search(query=query, limit=limit)
        except (httpx.HTTPError, ValueError, RuntimeError) as exc:
            logger.warning("Сбой fallback-провайдера %s (%s)", self._fallback_name, exc)
            return []


def build_search_provider(settings: Settings) -> ExternalSearchProvider:
    """Создаёт провайдера внешнего поиска: Tavily → SearXNG fallback (или SearXNG без ключа)."""
    if not settings.external_search_enabled:
        return NullSearchProvider()
    rate_limiter = RedisRateLimiter(settings) if settings.redis_url.strip() else None
    searxng_url = settings.enrichment_searxng_url.strip()
    searxng: ExternalSearchProvider = (
        SearxngSearchProvider(
            url=searxng_url,
            timeout_seconds=settings.enrichment_search_timeout_seconds,
            rate_limiter=rate_limiter,
        )
        if searxng_url
        else NullSearchProvider()
    )
    api_key = settings.enrichment_search_api_key.strip()
    if not api_key:
        return searxng
    tavily = TavilySearchProvider(
        api_key=api_key,
        url=settings.enrichment_search_url,
        timeout_seconds=settings.enrichment_search_timeout_seconds,
        rate_limiter=rate_limiter,
    )
    if not searxng_url:
        return tavily
    return FallbackSearchProvider(primary=tavily, fallback=searxng)
