"""Тесты эндпоинтов `GET /health` и `GET /api/v1/meta`."""

import socket

from fastapi.testclient import TestClient
import pytest

from app.api.health import HealthCheckService, get_health_service
from app.config import Settings
from app.main import create_app
from app.schemas.common import ComponentHealth, HealthResponse


def test_meta_endpoint_returns_limits_and_formats() -> None:
    """Проверяет возвращаемые лимиты, локали и форматы `/api/v1/meta`."""
    app = create_app()
    client = TestClient(app)

    response = client.get("/api/v1/meta")
    assert response.status_code == 200
    payload = response.json()
    assert payload["api_version"] == "v1"
    assert payload["supported_locales"] == ["ru", "en", "zh-CN"]
    assert "PDF" in payload["supported_formats"]
    assert "XLSX" in payload["supported_formats"]
    assert payload["limits"]["max_file_size_mib"] == 256
    codes = [item["code"] for item in payload["currencies"]]
    assert codes == [
        "USD",
        "EUR",
        "CNY",
        "RUB",
        "KZT",
        "GBP",
        "SGD",
        "HKD",
        "AED",
        "TRY",
        "INR",
        "JPY",
        "KRW",
        "CAD",
        "AUD",
    ]
    assert payload["locale_currencies"]["ru"] == "RUB"
    jpy = next(item for item in payload["currencies"] if item["code"] == "JPY")
    assert jpy["minor_units"] == 0


def test_health_endpoint_ok_and_degraded() -> None:
    """Проверяет коды `200` и `503` в `GET /health` при здоровой и деградированной инфраструктуре."""
    app = create_app()

    class HealthyStub(HealthCheckService):
        def check(self) -> HealthResponse:
            return HealthResponse(
                status="ok",
                environment="test",
                components={
                    "postgres": ComponentHealth(status="ok", detail="connected"),
                    "clamav": ComponentHealth(status="disabled", detail="disabled"),
                    "model_providers": ComponentHealth(status="ok", detail="configured"),
                },
            )

    class DegradedStub(HealthCheckService):
        def check(self) -> HealthResponse:
            return HealthResponse(
                status="degraded",
                environment="test",
                components={
                    "postgres": ComponentHealth(status="degraded", detail="unavailable"),
                },
            )

    app.dependency_overrides[get_health_service] = lambda: HealthyStub(Settings())
    client = TestClient(app)
    ok_res = client.get("/health")
    assert ok_res.status_code == 200
    assert ok_res.json()["status"] == "ok"

    app.dependency_overrides[get_health_service] = lambda: DegradedStub(Settings())
    deg_res = client.get("/health")
    assert deg_res.status_code == 503
    assert deg_res.json()["status"] == "degraded"


def test_health_service_internal_checks(monkeypatch: pytest.MonkeyPatch) -> None:
    """Проверяет реальные ветки `HealthCheckService` без внешней сети."""
    settings = Settings(
        sync_database_url="sqlite+pysqlite:///:memory:",
        clamav_enabled=False,
        openrouter_api_key="",
        local_vision_enabled=False,
        redis_url="redis://127.0.0.1:1/0",
        rabbitmq_url="amqp://guest:guest@127.0.0.1:1//",
        s3_endpoint_url="http://127.0.0.1:1",
    )
    service = HealthCheckService(settings)

    class _OkRedis:
        def ping(self) -> bool:
            return True

        def close(self) -> None:
            return None

    monkeypatch.setattr("redis.Redis.from_url", lambda *_a, **_k: _OkRedis())
    monkeypatch.setattr(
        "app.workers.outbox_dispatcher.rabbitmq_is_reachable",
        lambda *_a, **_k: True,
    )
    monkeypatch.setattr(
        "app.services.s3.S3StorageService.ensure_buckets",
        lambda self: None,
    )

    result = service.check()
    assert result.status == "ok"
    assert result.components["postgres"].status == "ok"
    assert result.components["redis"].status == "ok"
    assert result.components["rabbitmq"].status == "ok"
    assert result.components["s3"].status == "ok"
    assert result.components["clamav"].status == "disabled"
    assert result.components["model_providers"].status == "disabled"

    degraded_settings = Settings(
        sync_database_url="postgresql+psycopg://bad:bad@127.0.0.1:1/bad",
        clamav_enabled=True,
        clamav_host="127.0.0.1",
        clamav_port=1,
        openrouter_api_key="configured-in-test",
        redis_url="redis://127.0.0.1:1/0",
        rabbitmq_url="amqp://guest:guest@127.0.0.1:1//",
        s3_endpoint_url="http://127.0.0.1:1",
    )
    degraded_service = HealthCheckService(degraded_settings)
    monkeypatch.setattr(
        "redis.Redis.from_url",
        lambda *_a, **_k: (_ for _ in ()).throw(OSError("down")),
    )
    monkeypatch.setattr(
        "app.workers.outbox_dispatcher.rabbitmq_is_reachable",
        lambda *_a, **_k: False,
    )
    monkeypatch.setattr(
        "app.services.s3.S3StorageService.ensure_buckets",
        lambda self: (_ for _ in ()).throw(OSError("down")),
    )
    degraded_result = degraded_service.check()
    assert degraded_result.status == "degraded"
    assert degraded_result.components["postgres"].status == "degraded"
    assert degraded_result.components["redis"].status == "degraded"
    assert degraded_result.components["rabbitmq"].status == "degraded"
    assert degraded_result.components["s3"].status == "degraded"
    assert degraded_result.components["clamav"].status == "degraded"
    assert degraded_result.components["model_providers"].status == "ok"

    class _DummyConn:
        def __enter__(self) -> _DummyConn:
            return self

        def __exit__(self, *_args: object) -> None:
            return None

    def _fake_create_connection(*_args: object, **_kwargs: object) -> _DummyConn:
        return _DummyConn()

    monkeypatch.setattr(socket, "create_connection", _fake_create_connection)
    assert degraded_service._check_clamav().status == "ok"
