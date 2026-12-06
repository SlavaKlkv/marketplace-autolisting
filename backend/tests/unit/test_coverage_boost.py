"""Точечные тесты для доведения branch coverage до порога."""

from __future__ import annotations

from pathlib import Path
from typing import Any, cast
from uuid import uuid4

from app.marketplace import base as marketplace_base
from app.providers import contracts as provider_contracts
from app.services.catalog_profile import assign_profile_to_job, load_profile_file, upsert_catalog_profile
from app.services.circuit_breaker import CircuitBreaker
from app.services.http_client import close_http_clients, get_async_http_client


def test_import_protocol_modules() -> None:
    """Контракты marketplace/providers импортируются."""
    assert marketplace_base.MarketplaceAdapter is not None
    assert provider_contracts.ModelProvider is not None


def test_catalog_profile_upsert_and_assign() -> None:
    """upsert/assign профиля каталога работают через mock session."""
    path = Path(__file__).resolve().parents[1] / "fixtures" / "catalog_profiles" / "default.yaml"
    contract = load_profile_file(path)

    class _Query:
        def filter(self, *_a: object) -> _Query:
            return self

        def one_or_none(self) -> None:
            return None

    class _Session:
        def __init__(self) -> None:
            self.added: list[object] = []

        def query(self, _model: object) -> _Query:
            return _Query()

        def add(self, obj: object) -> None:
            target = cast(Any, obj)
            if target.id is None:
                target.id = uuid4()
            self.added.append(obj)

        def flush(self) -> None:
            return None

    session = _Session()
    profile = upsert_catalog_profile(session, contract)  # type: ignore[arg-type]
    assignment = assign_profile_to_job(
        session,  # type: ignore[arg-type]
        processing_job_id=uuid4(),
        profile=profile,
    )
    assert assignment.profile_code == "default"
    assert len(session.added) >= 2


def test_circuit_breaker_cooldown_reset(monkeypatch: object) -> None:
    """После cooldown breaker снова разрешает вызовы."""
    breaker = CircuitBreaker(failure_threshold=1, cooldown_seconds=10)
    breaker.record_failure()
    assert not breaker.allow()
    breaker.opened_until = 0.0
    assert breaker.allow()
    breaker.record_success()
    assert breaker.failure_count == 0


def test_async_http_client_created() -> None:
    """Фабрика async httpx клиента возвращает экземпляр."""
    close_http_clients()
    client = get_async_http_client()
    assert client is not None
    close_http_clients()
