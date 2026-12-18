"""Регрессия: telegram-bot должен получать креды WooCommerce (иначе «Разместить» → FAILED).

В CI тестовый контейнер backend копирует только `backend/`, без `environments/`,
поэтому при отсутствии корня репозитория тест скипается, а не падает.
"""

from __future__ import annotations

from pathlib import Path
import re

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[3]
COMPOSE_DIR = ROOT / "environments" / "docker"


class _ComposeLoader(yaml.SafeLoader):
    """SafeLoader с поддержкой Compose-тега `!override` (dev-оверрайды)."""


def _construct_override(loader: yaml.SafeLoader, node: yaml.Node) -> object:
    if isinstance(node, yaml.SequenceNode):
        return loader.construct_sequence(node, deep=True)
    if isinstance(node, yaml.MappingNode):
        return loader.construct_mapping(node, deep=True)
    return loader.construct_scalar(node)  # type: ignore[arg-type]


_ComposeLoader.add_constructor("!override", _construct_override)


def _compose_path(env: str) -> Path:
    path = COMPOSE_DIR / env / "docker-compose.yml"
    if not path.is_file():
        pytest.skip(
            f"{path} недоступен (в CI tests копирует только backend/) — compose-регрессия проверяется на полном дереве"
        )
    return path


def _load(env: str) -> dict:
    return yaml.load(_compose_path(env).read_text(encoding="utf-8"), Loader=_ComposeLoader) or {}  # noqa: S506


def _load_base() -> dict:
    path = COMPOSE_DIR / "base" / "docker-compose.yml"
    if not path.is_file():
        pytest.skip(
            f"{path} недоступен (в CI tests копирует только backend/) — compose-регрессия проверяется на полном дереве"
        )
    return yaml.load(path.read_text(encoding="utf-8"), Loader=_ComposeLoader) or {}  # noqa: S506


def _service_volume_targets(service: dict) -> list[str]:
    volumes: list = service.get("volumes") or []
    targets = []
    for item in volumes:
        if isinstance(item, str):
            parts = item.split(":")
            if len(parts) >= 2:
                targets.append(parts[1])
        elif isinstance(item, dict):
            target = item.get("target")
            if target:
                targets.append(str(target))
    return targets


@pytest.mark.parametrize("env", ["dev", "prod"])
def test_telegram_bot_mounts_woocommerce_secrets(env: str) -> None:
    compose = _load(env)
    services = compose.get("services") or {}
    bot = services.get("telegram-bot") or {}
    assert "/run/woocommerce" in _service_volume_targets(bot), (
        f"{env}: telegram-bot без тома woocommerce_secrets — публикация из бота вернёт CONNECTION_REQUIRED"
    )


def test_prod_telegram_bot_has_credentials_file_and_store_url() -> None:
    compose = _load("prod")
    bot = (compose.get("services") or {}).get("telegram-bot") or {}
    env = bot.get("environment") or {}
    assert env.get("WOOCOMMERCE_CREDENTIALS_FILE")
    assert env.get("WOOCOMMERCE_BASE_URL") == "http://woocommerce"
    assert "WOOCOMMERCE_PUBLIC_URL" in env


def test_development_compose_keeps_woocommerce_secrets_volume() -> None:
    dev_text = _compose_path("dev").read_text(encoding="utf-8")
    assert re.search(r"^\s{2}woocommerce_secrets:\s*$", dev_text, re.MULTILINE)

    prod_text = _compose_path("prod").read_text(encoding="utf-8")
    assert re.search(r"^\s{2}woocommerce_secrets:\s*$", prod_text, re.MULTILINE)


def test_clamav_service_has_memory_limit() -> None:
    """Регрессия OOM: у clamd должен быть лимит памяти, иначе на маленькой Docker VM
    контейнер вытесняется OOM-killer'ом хоста (exit 137 → SCAN_ERROR у пользователя).
    """
    base = _load_base()
    clamav = (base.get("services") or {}).get("clamav") or {}
    assert clamav.get("mem_limit"), "clamav без mem_limit — возможен OOM-kill и SCAN_ERROR на крупных PDF"
    assert clamav.get("memswap_limit"), "clamav без memswap_limit — лимит ОЗУ без запаса swap"
