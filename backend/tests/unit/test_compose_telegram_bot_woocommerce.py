"""Регрессия: telegram-bot должен получать креды WooCommerce (иначе «В магазин» → FAILED)."""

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


def _load(env: str) -> dict:
    path = COMPOSE_DIR / env / "docker-compose.yml"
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
    text = (COMPOSE_DIR / "dev" / "docker-compose.yml").read_text(encoding="utf-8")
    assert re.search(r"^\s{2}woocommerce_secrets:\s*$", text, re.MULTILINE)

    prod = (COMPOSE_DIR / "prod" / "docker-compose.yml").read_text(encoding="utf-8")
    assert re.search(r"^\s{2}woocommerce_secrets:\s*$", prod, re.MULTILINE)
