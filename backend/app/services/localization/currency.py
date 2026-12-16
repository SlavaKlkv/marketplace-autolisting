"""Цены и валюты отображения по локали."""

from __future__ import annotations

from collections.abc import Mapping
from decimal import Decimal
from typing import Any

from app.domain.normalization import format_money_amount
from app.providers.fx import ExchangeRateError, SnapshotExchangeRates


def _locale_currencies() -> dict[str, str]:
    """Валюты отображения по локали из справочника configs/currencies."""
    from app.services.currency_catalog import get_currency_catalog

    catalog = get_currency_catalog()
    result: dict[str, str] = {}
    for locale in ("ru", "en", "zh-CN"):
        currency = catalog.locale_currency(locale)
        if currency is not None:
            result[locale] = currency
    return result


def required_fx_pairs(price_currency: str | None, locales: list[str] | None = None) -> list[tuple[str, str]]:
    """Пары валют, которые должен покрывать снимок курса для локалей карточки."""
    if not price_currency:
        return []
    locale_map = _locale_currencies()
    targets = {locale_map[loc] for loc in (locales or list(locale_map)) if loc in locale_map}
    return sorted((price_currency, target) for target in targets if target != price_currency)


def price_display(
    price: Mapping[str, Any] | None, locale: str, snapshot: SnapshotExchangeRates | None
) -> dict[str, Any] | None:
    """Исходная цена и пересчёт в валюту локали по курсу снимка задачи (Decimal, без float)."""
    if not price:
        return None
    display: dict[str, Any] = {"original": {"amount": price["amount"], "currency": price["currency"]}}
    target = _locale_currencies().get(locale)
    if snapshot is None or target is None or target == price["currency"]:
        display["converted"] = None
        return display
    try:
        converted = snapshot.convert(Decimal(price["amount"]), price["currency"], target)
        rate = snapshot.rate(price["currency"], target)
    except ExchangeRateError:
        display["converted"] = None
        return display
    display["converted"] = {
        "amount": format_money_amount(converted, target),
        "currency": target,
        "rate": format(rate, "f"),
        "snapshot_fingerprint": snapshot.fingerprint,
    }
    return display
