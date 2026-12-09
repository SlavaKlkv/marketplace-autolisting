"""Тесты конфигурации и централизованной таксономии ошибок."""

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.config import Settings, get_settings
from app.database import create_async_engine_and_session, create_sync_engine_and_session
from app.errors import AppError, ErrorCategory, UploadErrorCode, register_exception_handlers


def test_settings_defaults_and_cors_list() -> None:
    """Проверяет значения по умолчанию MVP-лимитов и разбор CORS."""
    settings = Settings(cors_origins=" http://localhost:5173 , http://127.0.0.1:5173 , ")
    assert settings.max_file_size_mib == 256
    assert settings.max_task_size_gib == 1
    assert settings.max_files_per_task == 20
    assert settings.max_pdf_pages == 500
    assert settings.multipart_threshold_mib == 100
    assert settings.clamav_timeout_seconds == 300
    assert settings.external_search_enabled is True
    assert settings.ai_attribute_generation_enabled is False
    assert settings.cors_origin_list == ["http://localhost:5173", "http://127.0.0.1:5173"]
    assert get_settings() is get_settings()


def test_database_factories_dispose() -> None:
    """Проверяет создание синхронной и асинхронной фабрик SQLAlchemy."""
    sync_engine, sync_session = create_sync_engine_and_session("sqlite+pysqlite:///:memory:")
    assert sync_session is not None
    sync_engine.dispose()

    async_engine, async_session = create_async_engine_and_session("sqlite+aiosqlite:///:memory:")
    assert async_session is not None
    async_engine.sync_engine.dispose()


def test_centralized_exception_handlers_hide_internals() -> None:
    """Проверяет единый формат ошибок без утечки stack trace и секретов."""
    test_app = FastAPI()
    register_exception_handlers(test_app)

    @test_app.get("/app-err")
    async def raise_app_error() -> None:
        raise AppError(
            code=UploadErrorCode.FILE_TOO_LARGE.value,
            message="Файл превышает допустимый размер 256 MiB.",
            category=ErrorCategory.UPLOAD_VALIDATION,
            http_status=413,
        )

    @test_app.get("/validate/{item_id}")
    async def validate_param(item_id: int) -> dict[str, int]:
        return {"item_id": item_id}

    @test_app.get("/crash")
    async def raise_unexpected() -> None:
        raise RuntimeError("secret-dsn-password-must-not-leak")

    client = TestClient(test_app, raise_server_exceptions=False)

    res_app = client.get("/app-err", headers={"X-Request-ID": "req-123"})
    assert res_app.status_code == 413
    assert res_app.headers["X-Request-ID"] == "req-123"
    assert res_app.json()["error"]["code"] == "FILE_TOO_LARGE"

    res_val = client.get("/validate/not-an-int")
    assert res_val.status_code == 422
    assert res_val.json()["error"]["code"] == "REQUEST_VALIDATION_FAILED"

    res_crash = client.get("/crash")
    assert res_crash.status_code == 500
    body = res_crash.json()
    assert body["error"]["code"] == "INTERNAL_ERROR"
    assert "secret-dsn-password" not in str(body)
