"""Провайдеры внешнего поиска: `TavilySearchProvider`, `DuckDuckGoSearchProvider`, `FallbackSearchProvider`."""

from __future__ import annotations

from html import unescape
import logging
import re
from typing import TYPE_CHECKING, Any
from urllib.parse import parse_qs, unquote, urlparse

import httpx

from app.services.circuit_breaker import CircuitBreaker
from app.services.http_client import get_sync_http_client
from app.services.rate_limit import RedisRateLimiter

if TYPE_CHECKING:
    from app.config import Settings
    from app.providers.contracts import ExternalSearchProvider

logger = logging.getLogger(__name__)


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
        if self._rate_limiter is not None:
            try:
                allowed = self._rate_limiter.allow(
                    "tavily:search",
                    limit=self._rate_limit_max,
                    window_seconds=self._rate_limit_window_seconds,
                )
            except Exception as exc:  # noqa: BLE001 — при недоступности Redis деградируем fail-open
                logger.warning("Ошибка Redis rate limiter для Tavily, пропускаем проверку: %s", exc)
            else:
                if not allowed:
                    logger.warning("Tavily search пропущен: превышен rate limit")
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


_DDG_LINK_RE = re.compile(
    r'<a[^>]*class="[^"]*result__a[^"]*"[^>]*href="(?P<href>[^"]+)"[^>]*>(?P<title>.*?)</a>',
    re.IGNORECASE | re.DOTALL,
)
_DDG_SNIPPET_RE = re.compile(
    r'class="[^"]*result__snippet[^"]*"[^>]*>(?P<snippet>.*?)</(?:a|div|span)>',
    re.IGNORECASE | re.DOTALL,
)
_HTML_TAG_RE = re.compile(r"<[^>]+>")


def _clean_html_text(raw: str) -> str:
    return " ".join(unescape(_HTML_TAG_RE.sub(" ", raw)).split())


def _extract_ddg_url(href: str) -> str:
    cleaned = unescape(href).strip()
    if not cleaned:
        return ""
    parsed = urlparse(cleaned)
    qs = parse_qs(parsed.query)
    if "uddg" in qs and qs["uddg"]:
        return unquote(qs["uddg"][0]).strip()
    if cleaned.startswith("//"):
        return f"https:{cleaned}"
    return cleaned if cleaned.startswith(("http://", "https://")) else ""


class DuckDuckGoSearchProvider:
    """`ExternalSearchProvider` поверх публичной HTML-выдачи DuckDuckGo (без API-ключа)."""

    provider_name = "duckduckgo"

    def __init__(
        self,
        *,
        url: str = "https://html.duckduckgo.com/html/",
        timeout_seconds: float = 10.0,
        client: httpx.Client | None = None,
        circuit_breaker: CircuitBreaker | None = None,
        rate_limiter: RedisRateLimiter | None = None,
        rate_limit_max: int = 20,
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
        """Выполняет поиск через DuckDuckGo HTML и возвращает нормализованных кандидатов."""
        clean_query = query.strip()
        if not clean_query or limit <= 0:
            return []
        if not self._circuit_breaker.allow():
            logger.warning("DuckDuckGo search пропущен: circuit breaker открыт")
            return []
        if self._rate_limiter is not None:
            try:
                allowed = self._rate_limiter.allow(
                    "ddg:search",
                    limit=self._rate_limit_max,
                    window_seconds=self._rate_limit_window_seconds,
                )
            except Exception as exc:  # noqa: BLE001 — fail-open при недоступности Redis
                logger.warning("Ошибка Redis rate limiter для DuckDuckGo, пропускаем проверку: %s", exc)
            else:
                if not allowed:
                    logger.warning("DuckDuckGo search пропущен: превышен rate limit")
                    return []

        post_kwargs: dict[str, Any] = {
            "headers": {
                "User-Agent": "Mozilla/5.0 (compatible; MarketplaceAutoListing/1.0)",
                "Content-Type": "application/x-www-form-urlencoded",
            },
            "data": {"q": clean_query},
        }
        if self._uses_shared_client:
            post_kwargs["timeout"] = self._timeout_seconds
        try:
            response = self._client.post(self._url, **post_kwargs)
            response.raise_for_status()
            body = response.text
        except httpx.HTTPError, ValueError:
            self._circuit_breaker.record_failure()
            raise
        self._circuit_breaker.record_success()

        snippets = [_clean_html_text(m.group("snippet")) for m in _DDG_SNIPPET_RE.finditer(body)]
        hits: list[dict[str, Any]] = []
        for idx, match in enumerate(_DDG_LINK_RE.finditer(body)):
            if len(hits) >= limit:
                break
            target_url = _extract_ddg_url(match.group("href"))
            if not target_url:
                continue
            hits.append(
                {
                    "url": target_url,
                    "title": _clean_html_text(match.group("title")),
                    "domain": urlparse(target_url).hostname or "",
                    "snippet": snippets[idx] if idx < len(snippets) else "",
                }
            )
        return hits


class FallbackSearchProvider:
    """Пробует `primary` (например, Tavily) и при сбое или пустой выдаче переключается на `fallback` (DuckDuckGo)."""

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
        return self._fallback.search(query=query, limit=limit)


def build_search_provider(settings: Settings) -> ExternalSearchProvider:
    """Создаёт провайдера внешнего поиска: Tavily → DuckDuckGo fallback (или DuckDuckGo без ключа)."""
    if not settings.external_search_enabled:
        return NullSearchProvider()
    rate_limiter = RedisRateLimiter(settings) if settings.redis_url.strip() else None
    ddg = DuckDuckGoSearchProvider(
        timeout_seconds=settings.enrichment_search_timeout_seconds,
        rate_limiter=rate_limiter,
    )
    api_key = settings.enrichment_search_api_key.strip()
    if not api_key:
        return ddg
    tavily = TavilySearchProvider(
        api_key=api_key,
        url=settings.enrichment_search_url,
        timeout_seconds=settings.enrichment_search_timeout_seconds,
        rate_limiter=rate_limiter,
    )
    return FallbackSearchProvider(primary=tavily, fallback=ddg)
