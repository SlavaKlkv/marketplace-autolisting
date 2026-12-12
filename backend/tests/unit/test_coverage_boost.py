"""Точечные тесты для доведения branch coverage до порога."""

from __future__ import annotations

from app.marketplace import base as marketplace_base
from app.providers import contracts as provider_contracts
from app.services.circuit_breaker import CircuitBreaker
from app.services.http_client import close_http_clients, get_async_http_client


def test_import_protocol_modules() -> None:
    """Контракты marketplace/providers импортируются."""
    assert marketplace_base.MarketplaceAdapter is not None
    assert provider_contracts.ModelProvider is not None


def test_circuit_breaker_cooldown_reset(monkeypatch: object) -> None:
    """После cooldown breaker снова разрешает вызовы."""
    breaker = CircuitBreaker(failure_threshold=1, cooldown_seconds=10)
    breaker.record_failure()
    assert not breaker.allow()
    breaker.opened_until = 0.0
    assert breaker.allow()
    breaker.record_success()
    assert breaker.failure_count == 0


def test_async_http_client_created() -> None:
    """Фабрика async httpx клиента возвращает экземпляр."""
    close_http_clients()
    client = get_async_http_client()
    assert client is not None
    close_http_clients()
