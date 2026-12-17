"""Общие фикстуры Этапа 6: SQLite-сессия с ORM-схемой, карточки, mapping и фейковое хранилище."""

from collections.abc import Iterator
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest
from sqlalchemy import create_engine
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.errors import AppError, ErrorCategory
from app.export.mapping import ExportCard, ListingMapping, load_mapping
from app.models import Base, ProcessingJob

# В Docker TEST доступен только `backend/` (`/app`); mapping лежит в test fixtures.
FIXTURES_ROOT = Path(__file__).resolve().parents[2] / "fixtures"
DEFAULT_MAPPING_PATH = FIXTURES_ROOT / "marketplace_mappings" / "default_woocommerce.yaml"
REPO_ROOT = Path(__file__).resolve().parents[4]  # локально — корень репо; в Docker — `/`


@compiles(JSONB, "sqlite")
def _jsonb_as_json(_type: JSONB, _compiler: Any, **_kwargs: Any) -> str:
    """В unit-тестах JSONB хранится как JSON в SQLite."""
    return "JSON"


@pytest.fixture
def session_factory() -> Iterator[sessionmaker[Session]]:
    """Фабрика сессий поверх in-memory SQLite (общее соединение для потоков TestClient)."""
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    yield sessionmaker(engine, expire_on_commit=False)
    engine.dispose()


@pytest.fixture
def session(session_factory: sessionmaker[Session]) -> Iterator[Session]:
    """Сессия SQLite для unit-тестов сервисов."""
    with session_factory() as db:
        yield db


@pytest.fixture
def job(session: Session) -> ProcessingJob:
    """Сохранённая задача обработки."""
    item = ProcessingJob()
    session.add(item)
    session.commit()
    return item


@pytest.fixture
def mapping() -> ListingMapping:
    """Стандартный mapping WooCommerce из configs/."""
    return load_mapping(DEFAULT_MAPPING_PATH)


def make_card(
    *,
    card_id: UUID | None = None,
    version: int = 1,
    category: str | None = "tools",
    title: str | None = "Drill 500W",
    approval: str = "APPROVED",
    price: str | None = "19.999",
    extra_payload: dict[str, Any] | None = None,
) -> ExportCard:
    """Фабрика ExportCard для тестов."""
    payload: dict[str, Any] = {"brand_name": " ACME ", "manufacturer_model_code": "D-500", "gtin": "4006381333931"}
    if price is not None:
        payload["price"] = {"amount": price}
    payload.update(extra_payload or {})
    locales: dict[str, dict[str, Any]] = {}
    if title is not None:
        locales["en"] = {"title": title, "description": "  Reliable drill  "}
    return ExportCard(
        card_id=card_id or uuid4(),
        version=version,
        fingerprint=f"fp-{version}-{title}",
        approval_status=approval,
        category_code=category,
        payload=payload,
        locales=locales,
    )


class FakeStorage:
    """Фейковое хранилище артефактов с возможностью имитации сбоя."""

    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}
        self.put_calls = 0
        self.fail_next = 0

    def put_bytes(self, *, key: str, data: bytes, content_type: str, sha256: str) -> None:
        """Записывает объект или имитирует отказ S3."""
        self.put_calls += 1
        if self.fail_next > 0:
            self.fail_next -= 1
            raise AppError(
                code="STORAGE_ERROR",
                message="S3 недоступен",
                category=ErrorCategory.INFRASTRUCTURE,
                http_status=503,
                retryable=True,
            )
        self.objects[key] = data

    def download_url(self, *, key: str, filename: str | None = None, content_type: str | None = None) -> str:
        """Псевдо-ссылка на объект; имя файла и тип игнорируются."""
        return f"https://s3.test/{key}?sig=1"


@pytest.fixture
def storage() -> FakeStorage:
    """Фейковое хранилище."""
    return FakeStorage()
