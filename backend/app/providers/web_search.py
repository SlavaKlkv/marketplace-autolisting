"""Провайдеры внешнего поиска: `TavilySearchProvider` и безопасная заглушка `NullSearchProvider`."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any
from urllib.parse import urlparse

import httpx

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
    ) -> None:
        self._api_key = api_key
        self._url = url
        self._client = client or httpx.Client(timeout=timeout_seconds)

    def search(self, *, query: str, limit: int = 5) -> list[dict[str, Any]]:
        """Выполняет поиск через Tavily API и возвращает нормализованных кандидатов."""
        clean_query = query.strip()
        if not clean_query or limit <= 0:
            return []
        response = self._client.post(
            self._url,
            headers={"Content-Type": "application/json"},
            json={
                "api_key": self._api_key,
                "query": clean_query,
                "max_results": limit,
                "search_depth": "basic",
            },
        )
        response.raise_for_status()
        data = response.json()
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


def build_search_provider(settings: Settings) -> ExternalSearchProvider:
    """Создаёт провайдера внешнего поиска по настройкам; без API-ключа возвращает `NullSearchProvider`."""
    api_key = settings.enrichment_search_api_key.strip()
    if not api_key:
        return NullSearchProvider()
    return TavilySearchProvider(
        api_key=api_key,
        url=settings.enrichment_search_url,
        timeout_seconds=settings.enrichment_search_timeout_seconds,
    )
