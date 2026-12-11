"""Тесты глобальной настройки структурного логирования на базе structlog."""

from collections.abc import Iterator
import json
import logging
from typing import Any

from fastapi.testclient import TestClient
import pytest

from app.logging_config import (
    bind_log_context,
    clear_log_context,
    configure_logging,
    get_logger,
    resolve_log_format,
)
from app.main import create_app


@pytest.fixture(autouse=True)
def _restore_root_logger() -> Iterator[None]:
    """Сохраняет и восстанавливает состояние root-логгера после каждого теста."""
    root = logging.getLogger()
    saved_handlers = list(root.handlers)
    saved_level = root.level
    clear_log_context()
    try:
        yield
    finally:
        clear_log_context()
        root.handlers = saved_handlers
        root.setLevel(saved_level)


def test_resolve_log_format_handles_auto_and_explicit_modes() -> None:
    """Проверяет выбор формата вывода логов в зависимости от окружения."""
    assert resolve_log_format("auto", "prod") == "json"
    assert resolve_log_format("auto", "dev") == "console"
    assert resolve_log_format("auto", "test") == "console"
    assert resolve_log_format("json", "dev") == "json"
    assert resolve_log_format("console", "prod") == "console"


def test_json_logging_formats_structlog_and_stdlib_with_context(capsys: pytest.CaptureFixture[str]) -> None:
    """Проверяет JSON-вывод для structlog и stdlib logging с общим contextvars."""
    configure_logging(level="INFO", log_format="json", environment="prod")
    s_logger = get_logger("app.test.struct")
    std_logger = logging.getLogger("app.test.std")

    bind_log_context(job_id="job-42")
    s_logger.info("pipeline_step_done", cards=5)
    std_logger.info("stdlib_event %s", "ok")
    clear_log_context()

    lines = [line for line in capsys.readouterr().out.strip().splitlines() if line.strip()]
    assert len(lines) == 2

    struct_payload: dict[str, Any] = json.loads(lines[0])
    assert struct_payload["event"] == "pipeline_step_done"
    assert struct_payload["job_id"] == "job-42"
    assert struct_payload["cards"] == 5
    assert struct_payload["level"] == "info"
    assert struct_payload["logger"] == "app.test.struct"

    std_payload: dict[str, Any] = json.loads(lines[1])
    assert std_payload["event"] == "stdlib_event ok"
    assert std_payload["job_id"] == "job-42"
    assert std_payload["level"] == "info"
    assert std_payload["logger"] == "app.test.std"

    assert logging.getLogger("httpx").level == logging.WARNING


def test_console_logging_and_debug_third_party_level(capsys: pytest.CaptureFixture[str]) -> None:
    """Проверяет console-режим и сохранение уровня DEBUG для сторонних библиотек."""
    configure_logging(level="DEBUG", log_format="console", environment="dev")
    get_logger("app.test.console").debug("debug_visible", item="sku-1")

    output = capsys.readouterr().out
    assert "debug_visible" in output
    assert "sku-1" in output
    assert logging.getLogger("httpx").level == logging.DEBUG


def test_http_middleware_sets_and_propagates_request_id(capsys: pytest.CaptureFixture[str]) -> None:
    """Проверяет привязку X-Request-ID в middleware FastAPI и JSON-лог запроса."""
    app = create_app()
    configure_logging(level="INFO", log_format="json", environment="prod")
    client = TestClient(app)

    response = client.get("/api/v1/meta", headers={"X-Request-ID": "req-custom-777"})
    assert response.status_code == 200
    assert response.headers["X-Request-ID"] == "req-custom-777"

    lines = [line for line in capsys.readouterr().out.strip().splitlines() if line.strip()]
    completed_events = [json.loads(line) for line in lines if "http_request_completed" in line]
    assert completed_events
    assert completed_events[-1]["request_id"] == "req-custom-777"
    assert completed_events[-1]["status_code"] == 200
