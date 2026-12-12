"""Справочник валют: YAML, aliases, marketplace allowlist."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

from app.services.currency_catalog import (
    get_currency_catalog,
    load_currency_catalog_file,
    resolve_currency_catalog,
)


@pytest.fixture(autouse=True)
def _clear_catalog_cache() -> Iterator[None]:
    get_currency_catalog.cache_clear()
    yield
    get_currency_catalog.cache_clear()


def test_load_default_yaml_from_repo() -> None:
    catalog = get_currency_catalog()
    assert catalog.code == "default"
    assert len(catalog.enabled_codes()) == 15
    assert catalog.aliases_map()["$"] == "USD"
    assert catalog.aliases_map()["₽"] == "RUB"
    assert catalog.locale_currency("ru") == "RUB"
    assert catalog.minor_units("KRW") == 0


def test_marketplace_allowlist_empty_means_all_enabled() -> None:
    catalog = get_currency_catalog()
    assert catalog.marketplace_supported("woocommerce", "AED")
    assert not catalog.marketplace_supported("woocommerce", "XXX")


def test_marketplace_allowlist_restricts(tmp_path: Path) -> None:
    path = tmp_path / "default.yaml"
    path.write_text(
        """
code: default
version: "1"
currencies:
  - code: USD
    minor_units: 2
    enabled: true
  - code: RUB
    minor_units: 2
    enabled: true
  - code: EUR
    minor_units: 2
    enabled: false
marketplaces:
  woocommerce:
    supported_currencies: [USD]
""",
        encoding="utf-8",
    )
    catalog = load_currency_catalog_file(path)
    assert catalog.marketplace_supported("woocommerce", "USD")
    assert not catalog.marketplace_supported("woocommerce", "RUB")
    assert not catalog.marketplace_supported("woocommerce", "EUR")
    assert catalog.enabled_codes() == ["USD", "RUB"]


def test_resolve_missing_dir_returns_builtin() -> None:
    catalog = resolve_currency_catalog(Path("/nonexistent-currency-dir"), "default")
    assert catalog.version == "builtin"
    assert "USD" in catalog.enabled_codes()
