"""Переиспользуемые Redis-клиенты с пулом соединений на процесс."""

from __future__ import annotations

from typing import Any

_clients: dict[tuple[str, tuple[tuple[str, Any], ...]], Any] = {}


def get_redis_client(redis_url: str, **options: Any) -> Any:
    """Возвращает клиент Redis.from_url с кэшем по URL и опциям подключения."""
    cache_key = (redis_url, tuple(sorted(options.items())))
    client = _clients.get(cache_key)
    if client is None:
        from redis import Redis

        client = Redis.from_url(redis_url, **options)
        _clients[cache_key] = client
    return client


def close_redis_clients() -> None:
    """Закрывает все закэшированные клиенты (тесты и graceful shutdown)."""
    global _clients
    for client in _clients.values():
        try:
            client.close()
        except Exception:  # noqa: BLE001
            pass
    _clients = {}
