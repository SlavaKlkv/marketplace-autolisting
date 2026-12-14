"""Unit-тесты интеграции http_client, circuit_breaker и rate_limit в провайдерах и main."""

from __future__ import annotations

import asyncio
from decimal import Decimal
from typing import Any

from fastapi import FastAPI
import httpx
import pytest

from app.config import Settings
from app.main import _lifespan
from app.providers.fx import ExchangeRateError, HttpExchangeRateProvider
from app.providers.openrouter import OpenRouterChatProvider
from app.providers.web_search import TavilySearchProvider, build_search_provider
from app.services.circuit_breaker import CircuitBreaker
from app.services.rate_limit import RedisRateLimiter


class _FakeResponse:
    def __init__(self, payload: dict[str, Any], *, status_error: Exception | None = None) -> None:
        self._payload = payload
        self._status_error = status_error

    def raise_for_status(self) -> None:
        if self._status_error is not None:
            raise self._status_error

    def json(self, **_kwargs: Any) -> dict[str, Any]:
        return self._payload


class _FakeHttpClient:
    def __init__(self, responses: list[_FakeResponse | Exception]) -> None:
        self._responses = list(responses)
        self.calls: list[dict[str, Any]] = []

    def post(self, url: str, **kwargs: Any) -> _FakeResponse:
        self.calls.append({"method": "POST", "url": url, "kwargs": kwargs})
        item = self._responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    def get(self, url: str, **kwargs: Any) -> _FakeResponse:
        self.calls.append({"method": "GET", "url": url, "kwargs": kwargs})
        item = self._responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


class _StubRateLimiter:
    def __init__(self, result: bool | Exception) -> None:
        self._result = result
        self.calls: list[tuple[str, int, int]] = []

    def allow(self, key: str, *, limit: int, window_seconds: int) -> bool:
        self.calls.append((key, limit, window_seconds))
        if isinstance(self._result, Exception):
            raise self._result
        return self._result


def test_openrouter_uses_shared_client_and_circuit_breaker(monkeypatch: pytest.MonkeyPatch) -> None:
    """OpenRouterChatProvider берёт общий http_client с timeout и размыкает circuit breaker при ошибках."""
    fake_client = _FakeHttpClient(
        [
            httpx.ConnectError("boom"),
            _FakeResponse({"choices": [{"message": {"content": '{"ok": true}'}}]}),
        ]
    )
    monkeypatch.setattr("app.providers.openrouter.get_sync_http_client", lambda: fake_client)
    cb = CircuitBreaker(failure_threshold=1, cooldown_seconds=60.0)
    provider = OpenRouterChatProvider(api_key="k", model="m", timeout_seconds=12.5, circuit_breaker=cb)

    with pytest.raises(httpx.ConnectError):
        provider.generate_structured(prompt="p", schema_name="S", payload={"a": 1})

    assert fake_client.calls[0]["kwargs"]["timeout"] == 12.5
    assert cb.failure_count == 1

    # Пока цепь открыта — запрос не уходит в HTTP-клиент
    with pytest.raises(RuntimeError, match="circuit breaker"):
        provider.generate_structured(prompt="p", schema_name="S", payload={"a": 1})
    assert len(fake_client.calls) == 1

    # После сброса cooldown успешный ответ сбрасывает счётчик
    cb.opened_until = 0.0
    result = provider.generate_structured(prompt="p", schema_name="S", payload={"a": 2})
    assert result == {"ok": True}
    assert cb.failure_count == 0


def test_tavily_uses_shared_client_circuit_breaker_and_rate_limiter(monkeypatch: pytest.MonkeyPatch) -> None:
    """TavilySearchProvider использует общий http_client, circuit breaker и rate limiter (включая fail-open)."""
    fake_client = _FakeHttpClient(
        [
            httpx.ConnectError("down"),
            _FakeResponse({"results": [{"url": "https://example.com/p", "title": "P", "content": "S"}]}),
        ]
    )
    monkeypatch.setattr("app.providers.web_search.get_sync_http_client", lambda: fake_client)
    cb = CircuitBreaker(failure_threshold=1, cooldown_seconds=60.0)
    provider = TavilySearchProvider(api_key="tvly-key", timeout_seconds=7.5, circuit_breaker=cb)

    with pytest.raises(httpx.ConnectError):
        provider.search(query="item")
    assert fake_client.calls[0]["kwargs"]["timeout"] == 7.5

    # Открытый circuit breaker возвращает пустой список без HTTP-вызова
    assert provider.search(query="item") == []
    assert len(fake_client.calls) == 1

    # Rate limit deny блокирует вызов
    cb.opened_until = 0.0
    deny_limiter = _StubRateLimiter(False)
    provider_denied = TavilySearchProvider(
        api_key="tvly-key",
        client=fake_client,  # type: ignore[arg-type]
        rate_limiter=deny_limiter,  # type: ignore[arg-type]
    )
    assert provider_denied.search(query="item") == []
    assert len(fake_client.calls) == 1

    # Ошибка Redis rate limiter деградирует fail-open и пропускает запрос
    broken_limiter = _StubRateLimiter(RuntimeError("redis down"))
    provider_fail_open = TavilySearchProvider(
        api_key="tvly-key",
        client=fake_client,  # type: ignore[arg-type]
        rate_limiter=broken_limiter,  # type: ignore[arg-type]
    )
    hits = provider_fail_open.search(query="item")
    assert len(hits) == 1
    assert hits[0]["domain"] == "example.com"


def test_build_search_provider_wires_rate_limiter() -> None:
    """build_search_provider подключает RedisRateLimiter при наличии redis_url."""
    from app.providers.web_search import FallbackSearchProvider

    with_redis = build_search_provider(
        Settings(
            external_search_enabled=True,
            enrichment_search_api_key="tvly-1",
            enrichment_searxng_url="http://searxng:8080/search",
            redis_url="redis://localhost:6379/0",
        )
    )
    assert isinstance(with_redis, FallbackSearchProvider)
    assert isinstance(with_redis._primary, TavilySearchProvider)
    assert isinstance(with_redis._primary._rate_limiter, RedisRateLimiter)

    without_redis = build_search_provider(
        Settings(
            external_search_enabled=True,
            enrichment_search_api_key="tvly-1",
            enrichment_searxng_url="http://searxng:8080/search",
            redis_url="",
        )
    )
    assert isinstance(without_redis, FallbackSearchProvider)
    assert isinstance(without_redis._primary, TavilySearchProvider)
    assert without_redis._primary._rate_limiter is None


def test_fx_provider_uses_shared_client_and_circuit_breaker(monkeypatch: pytest.MonkeyPatch) -> None:
    """HttpExchangeRateProvider использует общий http_client и circuit breaker."""
    fake_client = _FakeHttpClient(
        [
            httpx.ConnectError("fx down"),
            _FakeResponse({"rates": {"EUR": Decimal("0.92")}}),
            _FakeResponse({"rates": {}}),
        ]
    )
    monkeypatch.setattr("app.providers.fx.get_sync_http_client", lambda: fake_client)
    cb = CircuitBreaker(failure_threshold=1, cooldown_seconds=60.0)
    provider = HttpExchangeRateProvider("https://fx.test/latest", timeout=4.0, circuit_breaker=cb)

    with pytest.raises(ExchangeRateError):
        provider.get_rate(base_currency="USD", target_currency="EUR")
    assert fake_client.calls[0]["kwargs"]["timeout"] == 4.0

    with pytest.raises(ExchangeRateError) as exc_info:
        provider.get_rate(base_currency="USD", target_currency="EUR")
    assert exc_info.value.code == "FX_CIRCUIT_OPEN"

    cb.opened_until = 0.0
    assert provider.get_rate(base_currency="USD", target_currency="EUR") == Decimal("0.92")
    assert cb.failure_count == 0

    with pytest.raises(ExchangeRateError):
        provider.get_rate(base_currency="USD", target_currency="GBP")
    assert cb.failure_count == 1


def test_app_lifespan_closes_http_clients(monkeypatch: pytest.MonkeyPatch) -> None:
    """Lifespan FastAPI закрывает глобальные HTTP-клиенты при остановке приложения."""
    closed: list[bool] = []
    monkeypatch.setattr("app.main.close_http_clients", lambda: closed.append(True))

    async def _run() -> None:
        async with _lifespan(FastAPI()):
            assert closed == []

    asyncio.run(_run())
    assert closed == [True]


def test_fx_provider_cascade_fallback_and_url_templates() -> None:
    """Цепочка HTTP-провайдеров поддерживает {base}/{base_lower} и каскадный фолбэк."""
    from app.providers.fx import StaticExchangeRateProvider, StaticOrHttpExchangeRateProvider

    failing_client = _FakeHttpClient([httpx.ConnectError("primary down")])
    cdn_client = _FakeHttpClient([_FakeResponse({"usd": {"rub": Decimal("91.5")}})])

    primary = HttpExchangeRateProvider(
        "https://open.er-api.com/v6/latest/{base}",
        client=failing_client,  # type: ignore[arg-type]
    )
    fallback = HttpExchangeRateProvider(
        "https://cdn.jsdelivr.net/npm/@fawazahmed0/currency-api@latest/v1/currencies/{base_lower}.json",
        client=cdn_client,  # type: ignore[arg-type]
    )
    static = StaticExchangeRateProvider({("USD", "RUB"): Decimal("80")})
    chained = StaticOrHttpExchangeRateProvider(static, [primary, fallback])

    assert chained.get_rate(base_currency="USD", target_currency="RUB") == Decimal("91.5")
    assert chained.last_source == "http"
    assert failing_client.calls[0]["url"] == "https://open.er-api.com/v6/latest/USD"
    assert cdn_client.calls[0]["url"].endswith("/currencies/usd.json")


def test_fx_provider_falls_back_to_db_before_static() -> None:
    """При отказе HTTP провайдер берёт последний курс из БД и только потом static."""
    from datetime import UTC, datetime
    from uuid import uuid4

    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from app.models import Base, PriceConversion, ProcessingJob
    from app.providers.fx import (
        DatabaseExchangeRateProvider,
        StaticExchangeRateProvider,
        StaticOrHttpExchangeRateProvider,
    )

    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(engine)
    with SessionLocal() as session:
        job = ProcessingJob(id=uuid4(), workflow_status="DONE")
        session.add(job)
        session.add(
            PriceConversion(
                processing_job_id=job.id,
                from_currency="USD",
                to_currency="RUB",
                rate=Decimal("83.45"),
                rate_timestamp=datetime.now(UTC),
                provider="open.er-api",
                snapshot_fingerprint="fp-db",
            )
        )
        session.commit()

        failing_http = HttpExchangeRateProvider(
            "https://open.er-api.com/v6/latest/{base}",
            client=_FakeHttpClient([httpx.ConnectError("down"), httpx.ConnectError("down")]),  # type: ignore[arg-type]
        )
        db_provider = DatabaseExchangeRateProvider(session)
        static = StaticExchangeRateProvider({("USD", "RUB"): Decimal("80"), ("EUR", "RUB"): Decimal("90")})
        chained = StaticOrHttpExchangeRateProvider(static, [failing_http], db=db_provider)

        assert chained.get_rate(base_currency="USD", target_currency="RUB") == Decimal("83.45")
        assert chained.last_source == "db"
        # Если пары нет в БД — откат на static
        assert chained.get_rate(base_currency="EUR", target_currency="RUB") == Decimal("90")
        assert chained.last_source == "static"
    engine.dispose()
