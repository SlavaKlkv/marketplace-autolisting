"""Провайдеры курсов валют (Decimal, ISO 4217) и согласованный снимок курсов на задачу.

`ExchangeRateProvider` (см. `app.providers.contracts`) возвращает курс одной пары. Для
отображения цен карточек в рамках одной задачи используется `SnapshotExchangeRates`: курсы
фиксируются один раз, получают fingerprint и сохраняются в `PriceConversion`, поэтому все
карточки задачи конвертируются по одному и тому же снимку. Смена снимка меняет fingerprint
и потому порождает новую PENDING-версию карточек (см. `card_versioning.apply_fx_snapshot`).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
import hashlib
import json
from typing import Any
from uuid import UUID

import httpx
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.domain.normalization import ISO_4217_CODES
from app.errors import AppError, ErrorCategory
from app.models import PriceConversion
from app.providers.contracts import ExchangeRateProvider
from app.schemas.domain import PriceConversionContract
from app.services.circuit_breaker import CircuitBreaker
from app.services.http_client import get_sync_http_client

# Валюты с нестандартным числом знаков после запятой (ISO 4217 minor units)
_MINOR_UNITS: dict[str, int] = {
    "JPY": 0,
    "KRW": 0,
    "VND": 0,
    "CLP": 0,
    "ISK": 0,
    "BHD": 3,
    "KWD": 3,
    "OMR": 3,
    "JOD": 3,
    "TND": 3,
}

RATE_QUANTUM = Decimal("0.00000001")


class ExchangeRateError(AppError):
    """Курс недоступен или некорректен (повтор допустим)."""

    def __init__(self, message: str, *, code: str = "FX_RATE_UNAVAILABLE", retryable: bool = True) -> None:
        super().__init__(
            code=code,
            message=message,
            category=ErrorCategory.PROVIDER_UNAVAILABLE,
            http_status=503,
            retryable=retryable,
        )


def normalize_iso_currency(code: str) -> str:
    """Возвращает код ISO 4217 в верхнем регистре либо бросает `ExchangeRateError`."""
    normalized = code.strip().upper()
    if normalized not in ISO_4217_CODES:
        raise ExchangeRateError(
            f"Неизвестный код валюты ISO 4217: {code!r}", code="FX_INVALID_CURRENCY", retryable=False
        )
    return normalized


def parse_rate(value: Any) -> Decimal:
    """Строгий разбор курса в `Decimal` (float запрещён: теряет точность)."""
    if isinstance(value, float) or isinstance(value, bool):
        raise ExchangeRateError(
            "Курс должен быть строкой или Decimal, не float", code="FX_INVALID_RATE", retryable=False
        )
    try:
        rate = Decimal(str(value))
    except InvalidOperation as exc:
        raise ExchangeRateError("Курс не является числом", code="FX_INVALID_RATE", retryable=False) from exc
    if not rate.is_finite() or rate <= 0:
        raise ExchangeRateError("Курс должен быть положительным", code="FX_INVALID_RATE", retryable=False)
    return rate


def quantize_money(amount: Decimal, currency: str) -> Decimal:
    """Округляет сумму до minor units валюты (ROUND_HALF_UP)."""
    digits = _MINOR_UNITS.get(currency, 2)
    return amount.quantize(Decimal(1).scaleb(-digits), rounding=ROUND_HALF_UP)


class StaticExchangeRateProvider:
    """Фиксированные курсы (тесты, офлайн-режим, fallback).

    Поддерживает прямой курс, обратный (`1/rate`) и кросс через общий хаб (обычно USD),
    если в таблице есть оба плеча.
    """

    def __init__(self, rates: Mapping[tuple[str, str], Decimal | str]) -> None:
        self._rates = {
            (normalize_iso_currency(base), normalize_iso_currency(target)): parse_rate(rate)
            for (base, target), rate in rates.items()
        }

    def _direct_or_inverse(self, base: str, target: str) -> Decimal | None:
        direct = self._rates.get((base, target))
        if direct is not None:
            return direct
        inverse = self._rates.get((target, base))
        if inverse is not None:
            return (Decimal(1) / inverse).quantize(RATE_QUANTUM, rounding=ROUND_HALF_UP)
        return None

    def get_rate(self, *, base_currency: str, target_currency: str) -> Decimal:
        base, target = normalize_iso_currency(base_currency), normalize_iso_currency(target_currency)
        if base == target:
            return Decimal(1)
        found = self._direct_or_inverse(base, target)
        if found is not None:
            return found
        mids = {code for pair in self._rates for code in pair}
        # USD первым: статический фолбэк задаётся хабом USD:QUOTE
        ordered_mids = ["USD", *[code for code in sorted(mids) if code != "USD"]]
        for mid in ordered_mids:
            if mid in {base, target}:
                continue
            leg_a = self._direct_or_inverse(base, mid)
            leg_b = self._direct_or_inverse(mid, target)
            if leg_a is not None and leg_b is not None:
                return (leg_a * leg_b).quantize(RATE_QUANTUM, rounding=ROUND_HALF_UP)
        raise ExchangeRateError(f"Нет курса {base}→{target}")


class HttpExchangeRateProvider:
    """HTTP-провайдер: `GET {base_url}?base=XXX` → JSON `{"rates": {"EUR": "0.9"}}` (разбор без float)."""

    def __init__(
        self,
        base_url: str,
        client: httpx.Client | None = None,
        timeout: float = 5.0,
        circuit_breaker: CircuitBreaker | None = None,
    ) -> None:
        self._base_url = base_url
        self._timeout = timeout
        self._uses_shared_client = client is None
        self._client = client or get_sync_http_client()
        self._circuit_breaker = circuit_breaker or CircuitBreaker()

    def get_rate(self, *, base_currency: str, target_currency: str) -> Decimal:
        base, target = normalize_iso_currency(base_currency), normalize_iso_currency(target_currency)
        if base == target:
            return Decimal(1)
        if not self._circuit_breaker.allow():
            raise ExchangeRateError(
                "Провайдер курсов временно недоступен (circuit breaker открыт)",
                code="FX_CIRCUIT_OPEN",
            )
        try:
            get_kwargs: dict[str, Any] = {}
            if "{base_lower}" in self._base_url:
                url = self._base_url.replace("{base_lower}", base.lower())
            elif "{base}" in self._base_url:
                url = self._base_url.replace("{base}", base)
            else:
                url = self._base_url
                get_kwargs["params"] = {"base": base}
            if self._uses_shared_client:
                get_kwargs["timeout"] = self._timeout
            response = self._client.get(url, **get_kwargs)
            response.raise_for_status()
            data = response.json(parse_float=Decimal)
        except (httpx.HTTPError, ValueError) as exc:
            self._circuit_breaker.record_failure()
            raise ExchangeRateError("Провайдер курсов недоступен") from exc
        raw_rates: Any = None
        if isinstance(data, dict):
            raw_rates = data.get("rates")
            if not isinstance(raw_rates, dict):
                raw_rates = data.get(base.lower())
        if not isinstance(raw_rates, dict):
            self._circuit_breaker.record_failure()
            raise ExchangeRateError(f"Провайдер не вернул курс {base}→{target}")
        normalized_rates = {str(k).upper(): v for k, v in raw_rates.items()}
        if target not in normalized_rates:
            self._circuit_breaker.record_failure()
            raise ExchangeRateError(f"Провайдер не вернул курс {base}→{target}")
        rate = parse_rate(normalized_rates[target])
        self._circuit_breaker.record_success()
        return rate


class DatabaseExchangeRateProvider:
    """Читает последний сохранённый курс из таблицы `price_conversions` (поддерживает обратный курс)."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def get_rate(self, *, base_currency: str, target_currency: str) -> Decimal:
        base, target = normalize_iso_currency(base_currency), normalize_iso_currency(target_currency)
        if base == target:
            return Decimal(1)
        try:
            direct = self._session.execute(
                select(PriceConversion.rate)
                .where(
                    PriceConversion.from_currency == base,
                    PriceConversion.to_currency == target,
                )
                .order_by(desc(PriceConversion.rate_timestamp), desc(PriceConversion.created_at))
                .limit(1)
            ).scalar_one_or_none()
            if direct is not None and direct > 0:
                return parse_rate(direct)
            inverse = self._session.execute(
                select(PriceConversion.rate)
                .where(
                    PriceConversion.from_currency == target,
                    PriceConversion.to_currency == base,
                )
                .order_by(desc(PriceConversion.rate_timestamp), desc(PriceConversion.created_at))
                .limit(1)
            ).scalar_one_or_none()
            if inverse is not None and inverse > 0:
                return (Decimal(1) / parse_rate(inverse)).quantize(RATE_QUANTUM, rounding=ROUND_HALF_UP)
        except Exception as exc:
            raise ExchangeRateError("БД курсов временно недоступна") from exc
        raise ExchangeRateError(f"Нет сохранённого курса {base}→{target} в БД")


class StaticOrHttpExchangeRateProvider:
    """Цепочка: HTTP-провайдеры по приоритету → последний курс из БД → статические курсы."""

    def __init__(
        self,
        static: StaticExchangeRateProvider,
        http: HttpExchangeRateProvider | Sequence[HttpExchangeRateProvider] | None = None,
        db: DatabaseExchangeRateProvider | None = None,
    ) -> None:
        self._static = static
        self._db = db
        if http is None:
            self._http_providers: tuple[HttpExchangeRateProvider, ...] = ()
        elif isinstance(http, HttpExchangeRateProvider):
            self._http_providers = (http,)
        else:
            self._http_providers = tuple(http)
        self.last_source = "static"

    def get_rate(self, *, base_currency: str, target_currency: str) -> Decimal:
        for provider in self._http_providers:
            try:
                rate = provider.get_rate(base_currency=base_currency, target_currency=target_currency)
            except ExchangeRateError as exc:
                if exc.code == "FX_INVALID_CURRENCY":
                    raise
                continue
            else:
                self.last_source = "http"
                return rate
        if self._db is not None:
            try:
                rate = self._db.get_rate(base_currency=base_currency, target_currency=target_currency)
            except ExchangeRateError as exc:
                if exc.code == "FX_INVALID_CURRENCY":
                    raise
            else:
                self.last_source = "db"
                return rate
        self.last_source = "static"
        return self._static.get_rate(base_currency=base_currency, target_currency=target_currency)


def snapshot_fingerprint(rates: Iterable[tuple[str, str, Decimal]], rate_timestamp: datetime | None) -> str:
    """Детерминированный fingerprint набора курсов и момента снимка."""
    payload = {
        "rates": sorted((base, target, format(rate, "f")) for base, target, rate in rates),
        "timestamp": rate_timestamp.isoformat() if rate_timestamp else None,
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


class SnapshotExchangeRates:
    """Согласованный снимок курсов на одну задачу: все конвертации используют одни и те же курсы."""

    def __init__(
        self,
        processing_job_id: UUID,
        rates: Mapping[tuple[str, str], Decimal],
        rate_timestamp: datetime | None = None,
        provider_name: str | None = None,
        fingerprint: str | None = None,
    ) -> None:
        self.processing_job_id = processing_job_id
        self.rates = {(base, target): parse_rate(rate) for (base, target), rate in rates.items()}
        self.rate_timestamp = rate_timestamp
        self.provider_name = provider_name
        # Сохранённый fingerprint не пересчитывается: tzinfo метки времени зависит от СУБД
        self.fingerprint = fingerprint or snapshot_fingerprint(
            ((base, target, rate) for (base, target), rate in self.rates.items()), rate_timestamp
        )

    @classmethod
    def capture(
        cls,
        provider: ExchangeRateProvider,
        *,
        processing_job_id: UUID,
        pairs: Iterable[tuple[str, str]],
        rate_timestamp: datetime | None = None,
        provider_name: str | None = None,
    ) -> SnapshotExchangeRates:
        """Запрашивает курсы у провайдера один раз и фиксирует их."""
        rates: dict[tuple[str, str], Decimal] = {}
        for base, target in pairs:
            base_code, target_code = normalize_iso_currency(base), normalize_iso_currency(target)
            if base_code != target_code:
                rates[(base_code, target_code)] = provider.get_rate(
                    base_currency=base_code, target_currency=target_code
                )
        return cls(processing_job_id, rates, rate_timestamp or datetime.now(UTC), provider_name)

    def rate(self, base_currency: str, target_currency: str) -> Decimal:
        """Курс из снимка (прямой или обратный); отсутствие пары — ошибка, а не молчаливый пересчёт."""
        base, target = normalize_iso_currency(base_currency), normalize_iso_currency(target_currency)
        if base == target:
            return Decimal(1)
        direct = self.rates.get((base, target))
        if direct is not None:
            return direct
        inverse = self.rates.get((target, base))
        if inverse is not None:
            return (Decimal(1) / inverse).quantize(RATE_QUANTUM, rounding=ROUND_HALF_UP)
        raise ExchangeRateError(
            f"В снимке задачи нет курса {base}→{target}", code="FX_PAIR_NOT_IN_SNAPSHOT", retryable=False
        )

    def convert(self, amount: Decimal, base_currency: str, target_currency: str) -> Decimal:
        """Конвертирует сумму по курсу снимка с округлением до minor units целевой валюты."""
        target = normalize_iso_currency(target_currency)
        return quantize_money(amount * self.rate(base_currency, target), target)

    def contracts(self) -> list[PriceConversionContract]:
        """Контракты курсов снимка (для API и валидации)."""
        return [
            PriceConversionContract(
                processing_job_id=self.processing_job_id,
                from_currency=base,
                to_currency=target,
                rate=rate,
                rate_timestamp=self.rate_timestamp,
                snapshot_fingerprint=self.fingerprint,
            )
            for (base, target), rate in sorted(self.rates.items())
        ]

    def summary(self) -> dict[str, Any]:
        """JSON-представление снимка для payload карточки и API."""
        return {
            "snapshot_fingerprint": self.fingerprint,
            "rate_timestamp": self.rate_timestamp.isoformat() if self.rate_timestamp else None,
            "rates": {f"{base}{target}": format(rate, "f") for (base, target), rate in sorted(self.rates.items())},
        }

    def persist(self, session: Session) -> list[PriceConversion]:
        """Сохраняет снимок; повторный вызов с тем же fingerprint идемпотентен."""
        existing = (
            session.query(PriceConversion)
            .filter(
                PriceConversion.processing_job_id == self.processing_job_id,
                PriceConversion.snapshot_fingerprint == self.fingerprint,
            )
            .all()
        )
        if existing:
            return existing
        rows = [
            PriceConversion(
                processing_job_id=self.processing_job_id,
                from_currency=base,
                to_currency=target,
                rate=rate,
                provider=self.provider_name,
                rate_timestamp=self.rate_timestamp,
                snapshot_fingerprint=self.fingerprint,
            )
            for (base, target), rate in sorted(self.rates.items())
        ]
        session.add_all(rows)
        session.flush()
        return rows

    @classmethod
    def load_latest(cls, session: Session, processing_job_id: UUID) -> SnapshotExchangeRates | None:
        """Загружает последний сохранённый снимок задачи (None, если снимка нет)."""
        newest = (
            session.query(PriceConversion)
            .filter(PriceConversion.processing_job_id == processing_job_id)
            .order_by(PriceConversion.created_at.desc(), PriceConversion.id)
            .first()
        )
        if newest is None:
            return None
        rows = (
            session.query(PriceConversion)
            .filter(
                PriceConversion.processing_job_id == processing_job_id,
                PriceConversion.snapshot_fingerprint == newest.snapshot_fingerprint,
            )
            .all()
        )
        return cls(
            processing_job_id,
            {(row.from_currency, row.to_currency): Decimal(str(row.rate)) for row in rows},
            newest.rate_timestamp,
            newest.provider,
            fingerprint=newest.snapshot_fingerprint,
        )

    @classmethod
    def get_or_capture(
        cls,
        session: Session,
        provider: ExchangeRateProvider,
        *,
        processing_job_id: UUID,
        pairs: Iterable[tuple[str, str]],
        provider_name: str | None = None,
    ) -> SnapshotExchangeRates:
        """Возвращает уже зафиксированный снимок задачи либо фиксирует новый (один снимок на задачу)."""
        snapshot = cls.load_latest(session, processing_job_id)
        if snapshot is not None:
            return snapshot
        snapshot = cls.capture(provider, processing_job_id=processing_job_id, pairs=pairs, provider_name=provider_name)
        snapshot.persist(session)
        return snapshot


def parse_static_rates(raw: str) -> dict[tuple[str, str], Decimal]:
    """Разбирает `USD:RUB=90,EUR:USD=1.08` в словарь курсов `Decimal` (пустая строка → пустой словарь)."""
    rates: dict[tuple[str, str], Decimal] = {}
    for item in (part.strip() for part in raw.split(",")):
        if not item:
            continue
        pair, _, value = item.partition("=")
        base, _, target = pair.partition(":")
        if not (base and target and value):
            raise ExchangeRateError(f"Некорректная запись курса: {item!r}", code="FX_INVALID_RATE", retryable=False)
        rates[(normalize_iso_currency(base), normalize_iso_currency(target))] = parse_rate(value)
    return rates
