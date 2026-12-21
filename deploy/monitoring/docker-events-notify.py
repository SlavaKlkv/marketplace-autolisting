#!/usr/bin/env python
"""Сторож падений контейнеров: слушает Docker events и шлёт уведомление в Telegram.

Запускается как сервис `docker-events-notify` (профиль `monitoring`). Читает поток
событий через Docker socket и отправляет сообщение в личный чат владельца
(MONITOR_TELEGRAM_CHAT_ID) через Bot API того же бота (TELEGRAM_BOT_TOKEN).
Ошибки доставки и обрывы сокета не роняют процесс — он переподключается.
"""

from __future__ import annotations

from http.client import HTTPConnection
import json
import logging
import os
import re
import socket
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

logger = logging.getLogger("docker-events-notify")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

DOCKER_SOCK = os.environ.get("DOCKER_SOCK", "/var/run/docker.sock")
TELEGRAM_API = os.environ.get("TELEGRAM_API", "https://api.telegram.org")
TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
CHAT_ID = os.environ.get("MONITOR_TELEGRAM_CHAT_ID", "").strip()

# Какие действия Docker считаем поводом для уведомления (через запятую).
ACTIONS = {
    item.strip() for item in os.environ.get("MONITOR_DOCKER_EVENTS", "die,unhealthy,oom").split(",") if item.strip()
}
# Сервисы-исключения: одноразовые контейнеры (например, woocommerce-setup с restart: no),
# чьё штатное завершение не должно слать тревогу.
IGNORED_SERVICES = {
    item.strip() for item in os.environ.get("MONITOR_IGNORED_SERVICES", "woocommerce-setup").split(",") if item.strip()
}
# Compose-проект, события которого мониторим. На VPS в одной Docker-сети живут и чужие
# сервисы (например, отдельный mcp-proxy), а одноразовые `docker run` вовсе без метки
# проекта — без фильтра они тоже шлют тревоги. Пустое значение = без фильтра по проекту.
MONITOR_COMPOSE_PROJECT = os.environ.get("MONITOR_COMPOSE_PROJECT", "mpa-prod").strip()
# Одноразовые сервисы: <service>-init / <service>-setup (s3-init, woocommerce-setup и т.п.).
_EPHEMERAL_SERVICE_RE = re.compile(r"(?:^|[-_])(?:init|setup)(?:[-_]\d+)?$")


class DockerSocketConnection(HTTPConnection):
    """HTTPConnection поверх unix-сокета Docker (http.client не умеет unix из коробки)."""

    def __init__(self, socket_path: str, timeout: float = 30.0) -> None:
        super().__init__("localhost", timeout=timeout)
        self.socket_path = socket_path
        self._sock: socket.socket | None = None

    def connect(self) -> None:
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        sock.settimeout(self.timeout)
        sock.connect(self.socket_path)
        self._sock = sock
        self.sock = sock


def _container_name(attrs: dict, actor: dict) -> str:
    return str(attrs.get("name") or actor.get("ID", "unknown"))


def _is_ignored(attrs: dict) -> bool:
    """Пропустить одноразовые сервисы из MONITOR_IGNORED_SERVICES или с суффиксом -init/-setup."""
    service = str(attrs.get("com.docker.compose.service", "")).strip()
    if service and IGNORED_SERVICES and service in IGNORED_SERVICES:
        return True
    if service and _EPHEMERAL_SERVICE_RE.search(service):
        return True
    if not IGNORED_SERVICES:
        return False
    # Фолбэк по имени сервиса: mpa-prod-<service>-1 или <service>-<service>-1.
    name = str(attrs.get("name", ""))
    return any(
        name == candidate or f"mpa-prod-{candidate}-" in name or f"-{candidate}-" in name
        for candidate in IGNORED_SERVICES
    )


def _is_monitored_project(attrs: dict) -> bool:
    """Событие относится к нашему compose-проекту (MONITOR_COMPOSE_PROJECT).

    Без метки проекта (ручной `docker run`, system-контейнеры вроде VPN) — не наше.
    Пустой MONITOR_COMPOSE_PROJECT отключает фильтр (мониторим все контейнеры).
    """
    if not MONITOR_COMPOSE_PROJECT:
        return True
    project = str(attrs.get("com.docker.compose.project", "")).strip()
    return project == MONITOR_COMPOSE_PROJECT


def _describe(action: str, attrs: dict, name: str) -> str:
    """Короткое человекочитаемое описание события Docker."""
    image = attrs.get("image", "")
    exit_code = attrs.get("exitCode")
    if action == "die":
        detail = f"остановлен (exit code {exit_code})" if exit_code is not None else "остановлен"
    elif action == "unhealthy":
        detail = "unhealthy (healthcheck не прошёл)"
    elif action == "oom":
        detail = "OOM (нехватка памяти)"
    else:
        detail = action
    suffix = f" [{image}]" if image else ""
    return f"⚠️ Контейнер {name}: {detail}{suffix}"


def _send_telegram(text: str) -> bool:
    """Отправить сообщение в личный чат через Bot API; никогда не бросает наружу."""
    if not TELEGRAM_BOT_TOKEN or not CHAT_ID:
        logger.warning("TELEGRAM_BOT_TOKEN/MONITOR_TELEGRAM_CHAT_ID не заданы — пропуск: %s", text)
        return False
    url = f"{TELEGRAM_API.rstrip('/')}/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    payload = urllib.parse.urlencode(
        {
            "chat_id": CHAT_ID,
            "text": text,
            "disable_web_page_preview": "true",
        }
    ).encode()
    request = urllib.request.Request(url, data=payload, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            if response.status != 200:
                logger.error("Telegram ответил %s: %s", response.status, response.read(200))
                return False
        return True
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        logger.error("Не удалось отправить уведомление в Telegram: %s", exc)
        return False


def _handle_line(raw: bytes) -> None:
    try:
        event = json.loads(raw)
    except json.JSONDecodeError:
        return
    action = str(event.get("Action", "")).split(":", 1)[0]
    if action not in ACTIONS:
        return
    actor = event.get("Actor") or {}
    attrs = actor.get("Attributes") or {}
    if not _is_monitored_project(attrs):
        logger.debug(
            "Пропущено событие '%s' вне проекта '%s': %s (project=%s)",
            action,
            MONITOR_COMPOSE_PROJECT,
            attrs.get("name", "?"),
            attrs.get("com.docker.compose.project", ""),
        )
        return
    if _is_ignored(attrs):
        logger.info("Пропущено событие '%s' для исключённого сервиса '%s'", action, attrs.get("name", "?"))
        return
    name = _container_name(attrs, actor)
    text = _describe(action, attrs, name)
    logger.info("Событие '%s' от '%s'", action, name)
    if _send_telegram(text):
        logger.info("Уведомление отправлено: %s", text)


def _iter_events() -> None:
    """Бесконечный поток событий Docker; реконнект при обрыве сокета."""
    while True:
        connection: DockerSocketConnection | None = None
        try:
            connection = DockerSocketConnection(DOCKER_SOCK)
            connection.request("GET", "/events")
            response = connection.getresponse()
            if response.status != 200:
                logger.error("Docker events ответил %s; повтор через 5с", response.status)
                time.sleep(5)
                continue
            logger.info(
                "Подключился к Docker events (actions=%s, ignored=%s, project=%s)",
                ",".join(sorted(ACTIONS)),
                ",".join(sorted(IGNORED_SERVICES)) or "—",
                MONITOR_COMPOSE_PROJECT or "все",
            )
            for raw in response:
                raw = raw.strip()
                if raw:
                    _handle_line(raw)
        except (OSError, TimeoutError) as exc:
            logger.warning("Поток Docker events прерван (%s); переподключение через 5с", exc)
            time.sleep(5)
        finally:
            if connection is not None:
                try:
                    connection.close()
                except OSError:
                    pass


def main() -> int:
    if not os.path.exists(DOCKER_SOCK):
        logger.error("Docker socket не найден: %s", DOCKER_SOCK)
        return 1
    if not TELEGRAM_BOT_TOKEN or not CHAT_ID:
        logger.warning(
            "TELEGRAM_BOT_TOKEN или MONITOR_TELEGRAM_CHAT_ID пуст — уведомления в Telegram выключены, "
            "события только логируются"
        )
    _iter_events()
    return 0


if __name__ == "__main__":
    sys.exit(main())
