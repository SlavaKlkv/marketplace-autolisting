"""Unit-тесты защиты HTTP API от перегрузки: rate limit, in-flight и размер тела."""

from __future__ import annotations

import asyncio
from collections.abc import MutableMapping
from typing import Any

from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.services.api_resilience import (
    ApiResilienceMiddleware,
    _is_heavy_path,
    close_api_resilience,
)


def _settings(**overrides: Any) -> Settings:
    return Settings(environment="test", fx_provider_url="", **overrides)


def _build_app(settings: Settings) -> FastAPI:
    """Минимальное приложение с единственным мидлварью, без БД и роутеров."""
    app = FastAPI()

    @app.get("/ping")
    async def ping() -> dict[str, str]:
        return {"pong": "ok"}

    @app.post("/echo")
    async def echo(payload: dict[str, Any]) -> dict[str, Any]:
        return {"size": len(payload.get("data", ""))}

    @app.get("/api/v1/cards/bulk/preview")
    async def heavy() -> dict[str, str]:
        return {"ok": "yes"}

    app.add_middleware(ApiResilienceMiddleware, settings=settings)
    return app


def test_heavy_path_detection() -> None:
    """Тяжёлые пути определяются по подстрокам из конфига."""
    heavy = ["/uploads", "/cards/bulk", "/regenerate", "/marketplace", "/admin"]
    assert _is_heavy_path("/api/v1/cards/bulk/preview", heavy)
    assert _is_heavy_path("/api/v1/uploads/sessions", heavy)
    assert not _is_heavy_path("/api/v1/meta", heavy)
    assert not _is_heavy_path("/api/v1/cards", heavy)


def test_rate_limit_blocks_after_threshold_and_sets_retry_after() -> None:
    """Превышение лимита даёт 429 с Retry-After и полем retryable=True."""
    app = _build_app(_settings(api_rate_limit_enabled=True, api_rate_limit_default=2, api_rate_limit_window_seconds=60))
    client = TestClient(app)
    assert client.get("/ping", headers={"X-Forwarded-For": "10.0.0.1"}).status_code == 200
    assert client.get("/ping", headers={"X-Forwarded-For": "10.0.0.1"}).status_code == 200
    blocked = client.get("/ping", headers={"X-Forwarded-For": "10.0.0.1"})
    assert blocked.status_code == 429
    assert blocked.headers["retry-after"].isdigit()
    body = blocked.json()
    assert body["error"]["code"] == "RATE_LIMITED"
    assert body["error"]["category"] == "RATE_LIMIT"
    assert body["error"]["retryable"] is True


def test_rate_limit_is_per_client() -> None:
    """Лимит считается оддельно для каждого клиента."""
    app = _build_app(_settings(api_rate_limit_enabled=True, api_rate_limit_default=1))
    client = TestClient(app)
    assert client.get("/ping", headers={"X-Forwarded-For": "10.0.0.1"}).status_code == 200
    assert client.get("/ping", headers={"X-Forwarded-For": "10.0.0.2"}).status_code == 200
    assert client.get("/ping", headers={"X-Forwarded-For": "10.0.0.1"}).status_code == 429


def test_heavy_and_standard_buckets_are_separate() -> None:
    """Тяжёлые операции имеют отдельный лимит и не исчерпывают обычный."""
    app = _build_app(_settings(api_rate_limit_enabled=True, api_rate_limit_default=10, api_rate_limit_heavy=1))
    client = TestClient(app)
    assert client.get("/api/v1/cards/bulk/preview", headers={"X-Forwarded-For": "10.0.0.1"}).status_code == 200
    assert client.get("/api/v1/cards/bulk/preview", headers={"X-Forwarded-For": "10.0.0.1"}).status_code == 429
    # Обычный API для того же клиента всё ещё доступен.
    assert client.get("/ping", headers={"X-Forwarded-For": "10.0.0.1"}).status_code == 200


def test_admin_bucket_does_not_compete_with_public() -> None:
    """Запросы с админ-заголовком считаются в отдельной корзине."""
    app = _build_app(_settings(api_rate_limit_enabled=True, api_rate_limit_default=1))
    client = TestClient(app)
    assert client.get("/ping", headers={"X-Forwarded-For": "10.0.0.1", "X-Admin-Token": "t"}).status_code == 200
    assert client.get("/ping", headers={"X-Forwarded-For": "10.0.0.1", "X-Admin-Token": "t"}).status_code == 429
    assert client.get("/ping", headers={"X-Forwarded-For": "10.0.0.1"}).status_code == 200


def test_health_is_exempt_from_checks() -> None:
    """Health-проба не ограничивается ни rate limit'ом, ни размером тела."""
    app = FastAPI()

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    app.add_middleware(
        ApiResilienceMiddleware,
        settings=_settings(api_rate_limit_enabled=True, api_rate_limit_default=1, api_max_body_bytes=1024),
    )
    client = TestClient(app)
    for _ in range(5):
        assert client.get("/health").status_code == 200


def test_rate_limit_disabled_by_default_in_test() -> None:
    """При выключенном флаге лимиты не применяются (unit-тесты не ломаются)."""
    app = _build_app(_settings(api_rate_limit_default=1))
    client = TestClient(app)
    for _ in range(5):
        assert client.get("/ping", headers={"X-Forwarded-For": "10.0.0.1"}).status_code == 200


def test_payload_too_large_returns_413_before_handler() -> None:
    """Тело больше лимита отклоняется 413 до выполнения обработчика."""
    app = _build_app(_settings(api_max_body_bytes=1024))
    client = TestClient(app)
    big = "x" * (2048)
    response = client.post("/echo", json={"data": big})
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "PAYLOAD_TOO_LARGE"
    # Небольшой payload проходит.
    assert client.post("/echo", json={"data": "ok"}).status_code == 200


def test_inflight_limit_returns_503() -> None:
    """При исчерпании лимита одновременных запросов возвращается 503."""
    app = FastAPI()
    gate = asyncio.Event()

    @app.get("/slow")
    async def slow() -> dict[str, str]:
        await gate.wait()
        return {"ok": "yes"}

    app.add_middleware(
        ApiResilienceMiddleware,
        settings=_settings(api_max_inflight_requests=1),
    )

    async def scenario() -> tuple[int, int]:
        first = asyncio.create_task(_asgi_get(app, "/slow"))
        await asyncio.sleep(0.05)
        second_code = await _asgi_get_code(app, "/slow")
        gate.set()
        first_code = (await first)["status"]
        return first_code, second_code

    first_code, second_code = asyncio.run(scenario())
    assert first_code == 200
    assert second_code == 503


async def _asgi_get(app: FastAPI, path: str) -> dict[str, Any]:
    """Выполняет ASGI-запрос и возвращает `{"status": ...}` без TestClient (для конкурентной проверки)."""
    scope = {
        "type": "http",
        "method": "GET",
        "path": path,
        "headers": [],
        "query_string": b"",
        "client": ("127.0.0.1", 12345),
    }

    async def receive() -> dict[str, Any]:
        return {"type": "http.request", "body": b"", "more_body": False}

    status_holder: dict[str, Any] = {}

    async def send(message: MutableMapping[str, Any]) -> None:
        if message["type"] == "http.response.start":
            status_holder["status"] = message["status"]

    await app(scope, receive, send)
    return status_holder


async def _asgi_get_code(app: FastAPI, path: str) -> int:
    result = await _asgi_get(app, path)
    return int(result["status"])


def test_close_api_resilience_is_idempotent() -> None:
    """Закрытие всех мидлварей не падает при повторных вызовах и не требует Redis."""

    async def scenario() -> None:
        app = _build_app(_settings(api_rate_limit_enabled=True))
        TestClient(app).get("/ping")
        await close_api_resilience()
        await close_api_resilience()

    asyncio.run(scenario())


def test_app_wires_resilience_middleware() -> None:
    """`create_app` подключает мидлварь защиты; дефолтный тестовый конфиг его не ограничивает."""
    app = create_app()
    assert any(m.cls is ApiResilienceMiddleware for m in app.user_middleware)
    client = TestClient(app)
    assert client.get("/api/v1/meta").status_code == 200


def test_media_upload_path_is_exempt_from_small_body_limit() -> None:
    """Загрузка фото (/cards/{id}/media) не режется общим 4 MiB-лимитом, а своим max_file_size_mib."""
    app = FastAPI()

    @app.post("/api/v1/cards/{card_id}/media")
    async def upload(request: Request) -> dict[str, int]:
        body = await request.body()
        return {"size": len(body)}

    app.add_middleware(
        ApiResilienceMiddleware,
        settings=_settings(api_max_body_bytes=1024, max_file_size_mib=1),
    )
    client = TestClient(app)
    # 2 KiB > общего лимита 1024, но < max_file_size_mib=1 MiB → пропускаем.
    ok = client.post("/api/v1/cards/x/media", content=b"a" * 2048)
    assert ok.status_code == 200
    assert ok.json()["size"] == 2048
    # Свыше 1 MiB — общий лимит тела для exempt-пути (=max_file_size_mib) отдаёт 413.
    too_big = client.post("/api/v1/cards/x/media", content=b"a" * (2 * 1024 * 1024))
    assert too_big.status_code == 413


def test_heavy_paths_config_default_covers_media_and_bulk() -> None:
    """Дефолтный список тяжёлых путей покрывает загрузки, медиа, bulk и админку."""
    settings = _settings()
    heavy = settings.api_heavy_paths
    for path in (
        "/api/v1/uploads/x",
        "/api/v1/cards/bulk/preview",
        "/api/v1/cards/1/media",
        "/api/v1/admin/diagnostics",
    ):
        assert _is_heavy_path(path, heavy), path
    for path in ("/api/v1/meta", "/api/v1/cards", "/api/v1/cards/1", "/health"):
        assert not _is_heavy_path(path, heavy), path


def test_db_pool_settings_defaults_and_sqlite_ignored() -> None:
    """Настройки пула БД имеют дефолты; для SQLite параметры пула не передаются."""
    from app.database import create_sync_engine_and_session

    settings = _settings()
    assert settings.db_pool_size == 10
    assert settings.db_max_overflow == 20
    engine, _ = create_sync_engine_and_session("sqlite+pysqlite:///:memory:", pool_size=3, max_overflow=1)
    engine.dispose()
