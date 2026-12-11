"""Долгоживущие httpx-клиенты для исходящих интеграций."""

from __future__ import annotations

import httpx

_client: httpx.Client | None = None
_async_client: httpx.AsyncClient | None = None


def get_sync_http_client() -> httpx.Client:
    """Возвращает переиспользуемый синхронный httpx.Client."""
    global _client
    if _client is None:
        _client = httpx.Client(timeout=30.0)
    return _client


def get_async_http_client() -> httpx.AsyncClient:
    """Возвращает переиспользуемый асинхронный httpx.AsyncClient."""
    global _async_client
    if _async_client is None:
        _async_client = httpx.AsyncClient(timeout=30.0)
    return _async_client


def close_http_clients() -> None:
    """Закрывает глобальные клиенты (для тестов и shutdown)."""
    global _client, _async_client
    if _client is not None:
        _client.close()
        _client = None
    if _async_client is not None:
        # sync close helper for tests; async apps should await aclose
        try:
            import asyncio

            asyncio.get_event_loop().create_task(_async_client.aclose())
        except Exception:
            pass
        _async_client = None
