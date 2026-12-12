"""ExchangeRateProvider: Decimal, ISO 4217, согласованный снимок курса на задачу."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
import json
from uuid import uuid4

import httpx
import pytest
from sqlalchemy.orm import Session

from app.models import ProcessingJob
from app.providers.fx import (
    RATE_QUANTUM,
    ExchangeRateError,
    HttpExchangeRateProvider,
    SnapshotExchangeRates,
    StaticExchangeRateProvider,
    StaticOrHttpExchangeRateProvider,
    normalize_iso_currency,
    parse_rate,
    parse_static_rates,
    quantize_money,
)

JOB = uuid4()


def _static() -> StaticExchangeRateProvider:
    return StaticExchangeRateProvider({("USD", "RUB"): "90.5", ("EUR", "USD"): Decimal("1.08")})


def _http(rates: dict[str, object] | None = None, status: int = 200) -> HttpExchangeRateProvider:
    body = json.dumps({"rates": rates if rates is not None else {"RUB": 0.0123}})

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.params["base"] == "CNY"
        return httpx.Response(status, text=body)

    return HttpExchangeRateProvider("https://fx.test/latest", httpx.Client(transport=httpx.MockTransport(handler)))


def test_iso_validation_and_rate_parsing() -> None:
    assert normalize_iso_currency(" usd ") == "USD"
    with pytest.raises(ExchangeRateError) as bad:
        normalize_iso_currency("XXQ")
    assert bad.value.code == "FX_INVALID_CURRENCY"
    assert parse_rate("1.25") == Decimal("1.25")
    for value in (1.25, True, "abc", "0", "-1", "NaN"):
        with pytest.raises(ExchangeRateError):
            parse_rate(value)


def test_static_provider_direct_inverse_same_and_missing() -> None:
    provider = _static()
    assert provider.get_rate(base_currency="usd", target_currency="RUB") == Decimal("90.5")
    assert provider.get_rate(base_currency="RUB", target_currency="USD") == Decimal("0.01104972")
    assert provider.get_rate(base_currency="USD", target_currency="USD") == 1
    with pytest.raises(ExchangeRateError):
        provider.get_rate(base_currency="USD", target_currency="CNY")


def test_static_provider_cross_via_usd_hub() -> None:
    provider = StaticExchangeRateProvider(
        {
            ("USD", "RUB"): "82.58",
            ("USD", "CNY"): "6.69",
            ("USD", "EUR"): "0.9265",
            ("USD", "KZT"): "470.39",
        }
    )
    # EUR→CNY = (1 / USD:EUR) * USD:CNY; каждое плечо квантуется как обратный курс
    eur_usd = (Decimal(1) / Decimal("0.9265")).quantize(RATE_QUANTUM)
    expected_eur_cny = (eur_usd * Decimal("6.69")).quantize(RATE_QUANTUM)
    assert provider.get_rate(base_currency="EUR", target_currency="CNY") == expected_eur_cny
    kzt_usd = (Decimal(1) / Decimal("470.39")).quantize(RATE_QUANTUM)
    expected_kzt_rub = (kzt_usd * Decimal("82.58")).quantize(RATE_QUANTUM)
    assert provider.get_rate(base_currency="KZT", target_currency="RUB") == expected_kzt_rub


def test_http_provider_parses_float_json_as_decimal() -> None:
    rate = _http().get_rate(base_currency="CNY", target_currency="RUB")
    assert rate == Decimal("0.0123")
    assert isinstance(rate, Decimal)
    assert _http().get_rate(base_currency="CNY", target_currency="CNY") == 1


def test_http_provider_errors() -> None:
    with pytest.raises(ExchangeRateError):
        _http(status=500).get_rate(base_currency="CNY", target_currency="RUB")
    with pytest.raises(ExchangeRateError):
        _http({"EUR": "1"}).get_rate(base_currency="CNY", target_currency="RUB")
    with pytest.raises(ExchangeRateError):
        _http({"RUB": 0}).get_rate(base_currency="CNY", target_currency="RUB")
    not_json = HttpExchangeRateProvider(
        "https://fx.test", httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, text="oops")))
    )
    with pytest.raises(ExchangeRateError):
        not_json.get_rate(base_currency="CNY", target_currency="RUB")


def test_composite_prefers_http_and_falls_back_to_static() -> None:
    static = StaticExchangeRateProvider({("CNY", "RUB"): "12.5"})
    composite = StaticOrHttpExchangeRateProvider(static, _http())
    assert composite.get_rate(base_currency="CNY", target_currency="RUB") == Decimal("0.0123")
    assert composite.last_source == "http"
    broken = StaticOrHttpExchangeRateProvider(static, _http(status=503))
    assert broken.get_rate(base_currency="CNY", target_currency="RUB") == Decimal("12.5")
    assert broken.last_source == "static"
    with pytest.raises(ExchangeRateError):
        broken.get_rate(base_currency="CNY", target_currency="ZZZ")
    assert StaticOrHttpExchangeRateProvider(static).get_rate(base_currency="CNY", target_currency="RUB") == Decimal(
        "12.5"
    )


def test_quantize_money_uses_minor_units() -> None:
    assert quantize_money(Decimal("10.005"), "USD") == Decimal("10.01")
    assert quantize_money(Decimal("10.5"), "JPY") == Decimal("11")
    assert quantize_money(Decimal("10.5"), "KRW") == Decimal("11")


def test_snapshot_is_consistent_and_deterministic() -> None:
    stamp = datetime(2026, 12, 7, tzinfo=UTC)
    snap = SnapshotExchangeRates.capture(
        _static(), processing_job_id=JOB, pairs=[("USD", "RUB"), ("USD", "USD")], rate_timestamp=stamp
    )
    again = SnapshotExchangeRates(JOB, {("USD", "RUB"): Decimal("90.5")}, stamp)
    assert snap.fingerprint == again.fingerprint
    assert snap.convert(Decimal("10"), "USD", "RUB") == Decimal("905.00")
    assert snap.convert(Decimal("905"), "RUB", "USD") == Decimal("10.00")
    assert snap.convert(Decimal("5"), "USD", "USD") == Decimal("5.00")
    other = SnapshotExchangeRates(JOB, {("USD", "RUB"): Decimal("91")}, stamp)
    assert other.fingerprint != snap.fingerprint
    assert snap.summary()["rates"] == {"USDRUB": "90.5"}
    assert snap.contracts()[0].rate == Decimal("90.5")
    with pytest.raises(ExchangeRateError) as missing:
        snap.rate("USD", "CNY")
    assert missing.value.code == "FX_PAIR_NOT_IN_SNAPSHOT"


def test_snapshot_persist_load_and_one_snapshot_per_job(session: Session) -> None:
    job = ProcessingJob()
    session.add(job)
    session.commit()
    calls: list[tuple[str, str]] = []

    class Counting:
        def get_rate(self, *, base_currency: str, target_currency: str) -> Decimal:
            calls.append((base_currency, target_currency))
            return Decimal("90.5")

    first = SnapshotExchangeRates.get_or_capture(
        session, Counting(), processing_job_id=job.id, pairs=[("USD", "RUB")], provider_name="counting"
    )
    session.commit()
    second = SnapshotExchangeRates.get_or_capture(session, Counting(), processing_job_id=job.id, pairs=[("USD", "RUB")])
    assert calls == [("USD", "RUB")]  # провайдер опрошен один раз
    assert second.fingerprint == first.fingerprint
    assert second.rate("USD", "RUB") == Decimal("90.5")
    assert len(first.persist(session)) == 1  # повторное сохранение идемпотентно
    assert SnapshotExchangeRates.load_latest(session, uuid4()) is None


def test_parse_static_rates() -> None:
    assert parse_static_rates("USD:RUB=90, EUR:USD=1.08,") == {
        ("USD", "RUB"): Decimal("90"),
        ("EUR", "USD"): Decimal("1.08"),
    }
    assert parse_static_rates("") == {}
    with pytest.raises(ExchangeRateError):
        parse_static_rates("USDRUB90")


def test_currency_catalog_enabled_codes() -> None:
    from app.services.currency_catalog import get_currency_catalog

    get_currency_catalog.cache_clear()
    catalog = get_currency_catalog()
    codes = catalog.enabled_codes()
    assert codes == [
        "USD",
        "EUR",
        "CNY",
        "RUB",
        "KZT",
        "GBP",
        "SGD",
        "HKD",
        "AED",
        "TRY",
        "INR",
        "JPY",
        "KRW",
        "CAD",
        "AUD",
    ]
    assert catalog.minor_units("JPY") == 0
    assert catalog.marketplace_supported("woocommerce", "USD")
