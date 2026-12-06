"""Тесты эндпоинтов `GET /health` и `GET /api/v1/meta`."""

import socket

from fastapi.testclient import TestClient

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


def test_health_service_internal_checks(monkeypatch: object) -> None:
    """Проверяет реальные ветки `HealthCheckService` без внешней сети."""
    # Проверяем сценарий с выключенным ClamAV и без API-ключей
    settings = Settings(
        sync_database_url="sqlite+pysqlite:///:memory:",
        clamav_enabled=False,
        gemini_api_key="",
        openrouter_api_key="",
    )
    service = HealthCheckService(settings)
    result = service.check()
    assert result.status == "ok"
    assert result.components["postgres"].status == "ok"
    assert result.components["clamav"].status == "disabled"
    assert result.components["model_providers"].status == "disabled"

    # Проверяем сценарий с недоступными БД и ClamAV и настроенным провайдером
    degraded_settings = Settings(
        sync_database_url="postgresql+psycopg://bad:bad@127.0.0.1:1/bad",
        clamav_enabled=True,
        clamav_host="127.0.0.1",
        clamav_port=1,
        gemini_api_key="configured-in-test",
    )
    degraded_service = HealthCheckService(degraded_settings)
    degraded_result = degraded_service.check()
    assert degraded_result.status == "degraded"
    assert degraded_result.components["postgres"].status == "degraded"
    assert degraded_result.components["clamav"].status == "degraded"
    assert degraded_result.components["model_providers"].status == "ok"

    # Проверяем успешный TCP-коннект ClamAV через мок сокета
    class _DummyConn:
        def __enter__(self) -> _DummyConn:
            return self

        def __exit__(self, *_args: object) -> None:
            return None

    def _fake_create_connection(*_args: object, **_kwargs: object) -> _DummyConn:
        return _DummyConn()

    monkeypatch.setattr(socket, "create_connection", _fake_create_connection)  # type: ignore[attr-defined]
    assert degraded_service._check_clamav().status == "ok"
