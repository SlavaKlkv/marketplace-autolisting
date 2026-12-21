"""Регрессия: профиль monitoring (Uptime Kuma + docker-events-notify) и фильтр событий.

Скрипт `deploy/monitoring/docker-events-notify.py` запускается в собственном контейнере
и не входит в пакет backend, поэтому тест проверяет его как файл: чистое поведение
(фильтр одноразовых сервисов, формат текста, безопасная отправка в Telegram) и
compose-интеграцию (профиль monitoring, порт Kuma только на localhost, read-only docker.sock).
В CI тестовый контейнер копирует только `backend/`, поэтому при отсутствии корня
репозитория тест скипается.
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import sys
from types import ModuleType

import pytest

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / "deploy" / "monitoring" / "docker-events-notify.py"
BASE_COMPOSE = ROOT / "environments" / "docker" / "base" / "docker-compose.yml"


def _load_script() -> ModuleType:
    if not SCRIPT.is_file():
        pytest.skip(f"{SCRIPT} недоступен (в CI tests копирует только backend/)")
    spec = importlib.util.spec_from_file_location("docker_events_notify", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture()
def notify() -> ModuleType:
    return _load_script()


def test_ignored_service_is_skipped(notify: ModuleType, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(notify, "IGNORED_SERVICES", {"woocommerce-setup"})
    attrs = {"name": "mpa-prod-woocommerce-setup-1", "com.docker.compose.service": "woocommerce-setup"}
    assert notify._is_ignored(attrs) is True


def test_real_service_is_not_ignored(notify: ModuleType, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(notify, "IGNORED_SERVICES", {"woocommerce-setup"})
    attrs = {"name": "mpa-prod-backend-1", "com.docker.compose.service": "backend"}
    assert notify._is_ignored(attrs) is False


@pytest.mark.parametrize("service", ["s3-init", "woocommerce-setup", "some_init"])
def test_ephemeral_service_is_ignored(notify: ModuleType, monkeypatch: pytest.MonkeyPatch, service: str) -> None:
    monkeypatch.setattr(notify, "IGNORED_SERVICES", set())
    attrs = {"name": f"mpa-prod-{service}-1", "com.docker.compose.service": service}
    assert notify._is_ignored(attrs) is True


def test_project_filter_accepts_own_container(notify: ModuleType, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(notify, "MONITOR_COMPOSE_PROJECT", "mpa-prod")
    attrs = {"name": "mpa-prod-backend-1", "com.docker.compose.project": "mpa-prod"}
    assert notify._is_monitored_project(attrs) is True


@pytest.mark.parametrize(
    "attrs",
    [
        {"name": "gemini-github-mcp-proxy", "com.docker.compose.project": "gemini-github-mcp-proxy"},
        {"name": "amnezia-awg2"},
        {"name": "loving_sutherland"},
    ],
)
def test_project_filter_skips_foreign_containers(
    notify: ModuleType, monkeypatch: pytest.MonkeyPatch, attrs: dict
) -> None:
    monkeypatch.setattr(notify, "MONITOR_COMPOSE_PROJECT", "mpa-prod")
    assert notify._is_monitored_project(attrs) is False


def test_project_filter_disabled_when_empty(notify: ModuleType, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(notify, "MONITOR_COMPOSE_PROJECT", "")
    assert notify._is_monitored_project({"name": "anything"}) is True


def test_handle_line_sends_only_for_own_project(notify: ModuleType, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(notify, "MONITOR_COMPOSE_PROJECT", "mpa-prod")
    monkeypatch.setattr(notify, "IGNORED_SERVICES", {"woocommerce-setup"})
    sent: list[str] = []

    def fake_send(text: str) -> bool:
        sent.append(text)
        return True

    monkeypatch.setattr(notify, "_send_telegram", fake_send)

    def event(name: str, project: str, exit_code: str = "137") -> bytes:
        attrs = {
            "name": name,
            "com.docker.compose.service": "backend",
            "image": "img",
            "exitCode": exit_code,
        }
        if project:
            attrs["com.docker.compose.project"] = project
        payload = {"Action": "die", "Actor": {"ID": "x", "Attributes": attrs}}
        return (json.dumps(payload) + "\n").encode()

    notify._handle_line(event("gemini-github-mcp-proxy", "gemini-github-mcp-proxy"))
    notify._handle_line(event("amnezia-awg2", ""))
    notify._handle_line(event("loving_sutherland", ""))
    assert sent == []

    notify._handle_line(event("mpa-prod-backend-1", "mpa-prod"))
    assert len(sent) == 1
    assert "mpa-prod-backend-1" in sent[0]


@pytest.mark.parametrize(
    ("action", "attrs", "expected"),
    [
        ("die", {"name": "mpa-prod-backend-1", "exitCode": "137"}, "exit code 137"),
        ("unhealthy", {"name": "mpa-prod-worker-catalog-1"}, "unhealthy"),
        ("oom", {"name": "mpa-prod-postgres-1"}, "OOM"),
    ],
)
def test_describe_mentions_container_and_reason(notify: ModuleType, action: str, attrs: dict, expected: str) -> None:
    text = notify._describe(action, attrs, attrs["name"])
    assert attrs["name"] in text
    assert expected in text


def test_send_telegram_is_safe_without_credentials(notify: ModuleType, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(notify, "TELEGRAM_BOT_TOKEN", "")
    monkeypatch.setattr(notify, "CHAT_ID", "")
    # Без токена/чата ничего не отправляется, но и исключение не бросается.
    assert notify._send_telegram("test") is False


def test_compose_monitoring_profile_contract() -> None:
    if not BASE_COMPOSE.is_file():
        pytest.skip("compose недоступен (в CI tests копирует только backend/)")
    text = BASE_COMPOSE.read_text(encoding="utf-8")

    for service in ("uptime-kuma:", "docker-events-notify:", "caddy-monitor:"):
        assert service in text, f"в base compose нет сервиса {service}"

    # Все три сервиса — только в профиле monitoring, порт Kuma не публикуется на хост,
    # а docker.sock монтируется read-only.
    assert 'profiles: ["monitoring"]' in text
    assert "127.0.0.1:${MONITOR_UI_PORT:-8443}:8443" in text
    assert "/var/run/docker.sock:/var/run/docker.sock:ro" in text


def test_deploy_script_keeps_running_monitoring_profile() -> None:
    deploy = ROOT / "deploy" / "scripts" / "deploy.sh"
    if not deploy.is_file():
        pytest.skip("deploy.sh недоступен (в CI tests копирует только backend/)")
    text = deploy.read_text(encoding="utf-8")
    # Релизный `up -d --remove-orphans` не должен сносить уже запущенный мониторинг.
    assert "--profile monitoring" in text
    assert ".deploy-state/monitoring" in text
