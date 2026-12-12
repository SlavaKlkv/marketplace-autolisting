"""Общие фикстуры Этапа 5: SQLite in-memory со схемой ORM и фабрики карточек."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4
import warnings

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.exc import SAWarning
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.agents.card_content import CardContentAgent
from app.agents.contracts import CardContentInput
from app.api.v1.stage5_deps import get_card_agent
from app.config import Settings, get_settings
from app.deps import get_sync_session
from app.main import create_app
from app.models import Base, ProcessingJob, ProductCard
from app.providers.fx import SnapshotExchangeRates
from app.services.card_versioning import create_card
from app.services.content_profile import ContentProfileContract, load_content_profile_file
from app.services.localization import build_locales


@compiles(JSONB, "sqlite")
def _jsonb_as_json(_type: Any, _compiler: Any, **_kw: Any) -> str:
    """JSONB → JSON для SQLite в unit-тестах (в проде используется PostgreSQL)."""
    return "JSON"


@pytest.fixture(autouse=True)
def _ignore_sqlite_decimal_warning() -> Iterator[None]:
    """SQLite не хранит Decimal нативно — SQLAlchemy предупреждает; логика тестов от этого не зависит."""
    with warnings.catch_warnings():
        warnings.filterwarnings("ignore", message=".*does \\*not\\* support Decimal.*", category=SAWarning)
        yield


# В Docker TEST дерево — только `backend/` (`/app`), поэтому берём fixture, а не корневой configs/
PROFILE_PATH = Path(__file__).resolve().parents[2] / "fixtures" / "content_profiles" / "default.yaml"


def load_profile() -> ContentProfileContract:
    """Профиль контента из репозитория (`configs/content_profiles/default.yaml`)."""
    return load_content_profile_file(PROFILE_PATH)


FACTS: dict[str, Any] = {
    "title": "Кресло офисное Comfort",
    "brand": "Ergo",
    "model_code": "EC-100",
    "color": "чёрный",
    "material": "экокожа",
    "dimensions": "60x60x120 см",
    "price": "1200.50",
    "currency": "RUB",
    "description": "Кресло для работы, нагрузка до 120 кг.",
}


@pytest.fixture
def session() -> Iterator[Session]:
    engine = create_engine(
        "sqlite+pysqlite:///:memory:", poolclass=StaticPool, connect_args={"check_same_thread": False}
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(engine, expire_on_commit=False)
    with factory() as db:
        yield db
    engine.dispose()


@pytest.fixture
def session_factory(session: Session) -> sessionmaker[Session]:
    return sessionmaker(session.get_bind(), expire_on_commit=False)


@pytest.fixture
def job(session: Session) -> ProcessingJob:
    item = ProcessingJob(workflow_status="READY_FOR_REVIEW", max_ai_budget=Decimal("5"), ai_budget_currency="USD")
    session.add(item)
    session.commit()
    return item


@pytest.fixture
def make_card(session: Session, job: ProcessingJob) -> Callable[..., ProductCard]:
    def factory(facts: dict[str, Any] | None = None, *, snapshot: SnapshotExchangeRates | None = None) -> ProductCard:
        agent = CardContentAgent(load_profile())
        result = agent.run(
            CardContentInput(processing_job_id=job.id, product_id=uuid4(), confirmed_facts=facts or FACTS)
        )
        locales = build_locales(result.card.payload, profile=agent.profile, snapshot=snapshot)
        card = create_card(session, processing_job_id=job.id, contract=result.card, locales=locales)
        session.commit()
        return card

    return factory


@pytest.fixture
def client(session_factory: sessionmaker[Session]) -> Iterator[TestClient]:
    app = create_app()

    def _session() -> Iterator[Session]:
        with session_factory() as db:
            yield db

    app.dependency_overrides[get_sync_session] = _session
    # Unit-тесты не ходят в OpenRouter даже если ключ есть в локальном `.env`.
    app.dependency_overrides[get_card_agent] = lambda: CardContentAgent(profile=load_profile())
    app.dependency_overrides[get_settings] = lambda: fixed_settings(openrouter_api_key="")
    yield TestClient(app)


@pytest.fixture
def admin_client(client: TestClient) -> TestClient:
    """Клиент админ-API: без токена в окружении test доступ открыт."""
    return client


def fixed_settings(**overrides: Any) -> Settings:
    return Settings(**{"environment": "test", "fx_provider_url": "", **overrides})


def override_settings(client: TestClient, **overrides: Any) -> None:
    """Подменяет Settings на уровне приложения."""
    client.app.dependency_overrides[get_settings] = lambda: fixed_settings(**overrides)  # type: ignore[attr-defined]


def new_uuid() -> UUID:
    return uuid4()
