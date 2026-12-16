"""Универсальное маскирование секретов и сбор безопасного диагностического отчёта."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime
import json
import re
from typing import Any
from urllib.parse import urlsplit

import httpx

from app.api.health import HealthCheckService
from app.config import Settings

REDACTED = "[REDACTED]"

# Упорядоченный список паттернов маскирования: от более специфичных к общим.
_REDACT_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    # PEM / приватные ключи
    (
        re.compile(r"-----BEGIN [A-Z0-9 ]+PRIVATE KEY-----[\s\S]+?-----END [A-Z0-9 ]+PRIVATE KEY-----"),
        REDACTED,
    ),
    # Пароли внутри DSN: scheme://user:password@host и scheme://:password@host (Redis)
    (
        re.compile(r"([a-zA-Z][a-zA-Z0-9+.-]*://[^/\s:@]*:)([^/\s@]+)(@)"),
        rf"\1{REDACTED}\3",
    ),
    # Authorization: Bearer <token>
    (
        re.compile(r"(?i)(Bearer\s+)([A-Za-z0-9._\-~+/]+=*)"),
        rf"\1{REDACTED}",
    ),
    # Telegram Bot API token в URL: /bot123456:ABC-DEF.../
    (
        re.compile(r"(/bot)(\d+:[A-Za-z0-9_\-]+)"),
        rf"\1{REDACTED}",
    ),
    # Распространённые префиксы API-ключей (OpenAI/OpenRouter/GitHub/Stripe/AWS/Telegram)
    (
        re.compile(r"\b(sk-or-v1-[A-Za-z0-9_\-]{12,}|sk-[A-Za-z0-9_\-]{16,}|ghp_[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16})\b"),
        REDACTED,
    ),
    # key=value / "secret": "value" / token: value
    (
        re.compile(
            r"(?i)((?:api[_-]?key|secret|password|passwd|token|authorization|consumer[_-]?secret|access[_-]?key)"
            r'["\']?\s*[:=]\s*["\']?)([^\s"\',;&}]+)'
        ),
        rf"\1{REDACTED}",
    ),
)


def redact(text: str, extra_secrets: Sequence[str] = ()) -> str:
    """Маскирует секреты, токены и пароли в произвольной строке."""
    result = text
    for secret in extra_secrets:
        if secret:
            result = result.replace(secret, REDACTED)
    for pattern, replacement in _REDACT_PATTERNS:
        result = pattern.sub(replacement, result)
    return result


def extract_url_secrets(url: str) -> list[str]:
    """Извлекает чувствительные фрагменты из URL (пароль, query-параметры)."""
    if not url:
        return []
    parts = urlsplit(url)
    secrets: list[str] = []
    if parts.password:
        secrets.append(parts.password)
    if parts.query:
        secrets.append(parts.query)
    return secrets


def sanitize_error_message(exc: Exception, extra_secrets: Sequence[str] = (), max_len: int = 240) -> str:
    """Маскирует секреты и URL-токены в тексте ошибки перед записью в ответ или журнал."""
    if isinstance(exc, httpx.HTTPStatusError):
        return f"HTTP {exc.response.status_code}"
    raw = str(exc) or type(exc).__name__
    cleaned = redact(raw, extra_secrets=extra_secrets)
    return cleaned[:max_len]


def _safe_config_snapshot(settings: Settings) -> dict[str, Any]:
    """Формирует срез конфигурации для диагностики (без прямого вывода секретов)."""
    raw: dict[str, Any] = {
        "app_name": settings.app_name,
        "environment": settings.environment,
        "default_ui_locale": settings.default_ui_locale,
        "database_url": settings.sync_database_url,
        "redis_url": settings.redis_url,
        "s3_endpoint": getattr(settings, "s3_endpoint_url", ""),
        "s3_bucket": getattr(settings, "s3_bucket_name", ""),
        "clamav_enabled": getattr(settings, "clamav_enabled", False),
        "external_search_enabled": settings.external_search_enabled,
        "ai_attribute_generation_enabled": settings.ai_attribute_generation_enabled,
        "admin_auth_enabled": bool(getattr(settings, "admin_api_token", "")),
        "ai_token_configured": bool(getattr(settings, "ai_access_token", "")),
        "limits": {
            "max_file_size_mib": settings.max_file_size_mib,
            "max_task_size_gib": settings.max_task_size_gib,
            "max_files_per_task": settings.max_files_per_task,
            "max_pdf_pages": settings.max_pdf_pages,
        },
    }
    return raw


def build_diagnostics_report(settings: Settings) -> dict[str, Any]:
    """Собирает диагностический отчёт по компонентам и конфигурации с полным авто-маскированием."""
    health = HealthCheckService(settings).check()
    report = {
        "generated_at": datetime.now(UTC).isoformat(),
        "status": health.status,
        "environment": health.environment,
        "components": {name: item.model_dump() for name, item in health.components.items()},
        "config": _safe_config_snapshot(settings),
    }
    serialized = json.dumps(report, ensure_ascii=False)
    redacted_json = redact(serialized)
    result: dict[str, Any] = json.loads(redacted_json)
    return result
