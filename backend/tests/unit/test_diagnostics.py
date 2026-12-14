"""Unit-тесты санитайзера секретов и диагностического отчёта."""

from __future__ import annotations

from unittest.mock import patch

import httpx

from app.config import Settings
from app.schemas.common import ComponentHealth, HealthResponse
from app.services.diagnostics import (
    REDACTED,
    build_diagnostics_report,
    extract_url_secrets,
    redact,
    sanitize_error_message,
)


def test_redact_masks_dsn_bearer_keys_and_telegram_tokens() -> None:
    """redact маскирует пароли в DSN, Bearer-токены, API-ключи и Telegram-токены."""
    sample = (
        "postgres://admin:supersecret@db:5432/app "
        "Authorization: Bearer eyJhbGciOiJIUzI1NiJ9.abc.def "
        "https://api.telegram.org/bot123456:AAH-secret_token/sendMessage "
        "openrouter=sk-or-v1-1234567890abcdef1234567890 "
        "api_key=my_raw_secret_value"
    )
    cleaned = redact(sample)
    assert "supersecret" not in cleaned
    assert "eyJhbGciOiJIUzI1NiJ9" not in cleaned
    assert "AAH-secret_token" not in cleaned
    assert "sk-or-v1-1234567890" not in cleaned
    assert "my_raw_secret_value" not in cleaned
    assert cleaned.count(REDACTED) >= 5


def test_extract_url_secrets_and_sanitize_error_message() -> None:
    """extract_url_secrets извлекает пароль и query; sanitize_error_message скрывает их."""
    url = "https://user:s3cr3t@hooks.example.com/notify?token=abc123"
    secrets = extract_url_secrets(url)
    assert "s3cr3t" in secrets
    assert "token=abc123" in secrets

    err = RuntimeError(f"Failed calling {url}")
    msg = sanitize_error_message(err, extra_secrets=secrets)
    assert "s3cr3t" not in msg
    assert "token=abc123" not in msg

    req = httpx.Request("POST", "https://example.com/hook?key=secret")
    resp = httpx.Response(502, request=req)
    http_err = httpx.HTTPStatusError("bad gateway", request=req, response=resp)
    assert sanitize_error_message(http_err) == "HTTP 502"


def test_build_diagnostics_report_redacts_database_credentials() -> None:
    """build_diagnostics_report возвращает статусы компонентов и маскирует пароли в DSN."""
    settings = Settings(
        sync_database_url="postgresql+psycopg://app:very_secret_pwd@localhost:5432/mpa",
        redis_url="redis://:redis_secret@localhost:6379/0",
    )
    fake_health = HealthResponse(
        status="ok",
        environment="test",
        components={"postgres": ComponentHealth(status="ok", detail="connected")},
    )
    with patch("app.services.diagnostics.HealthCheckService.check", return_value=fake_health):
        report = build_diagnostics_report(settings)

    assert report["status"] == "ok"
    assert "very_secret_pwd" not in report["config"]["database_url"]
    assert REDACTED in report["config"]["database_url"]
    assert "redis_secret" not in report["config"]["redis_url"]
