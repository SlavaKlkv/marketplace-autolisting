"""API-тесты /api/v1/exports: создание, идемпотентность, список, метаданные, скачивание и ошибки."""

from collections.abc import Iterator
from pathlib import Path
from uuid import uuid4

from fastapi.testclient import TestClient
import pytest
from sqlalchemy.orm import Session, sessionmaker

from app.api.v1.exports import get_export_storage
from app.config import Settings, get_settings
from app.deps import get_sync_session
from app.main import create_app
from app.models import ProcessingJob, ProductCard, ProductCardLocale
from tests.unit.stage6.conftest import REPO_ROOT, FakeStorage


@pytest.fixture
def storage_stub() -> FakeStorage:
    """Фейковое хранилище, подменяющее S3 в API."""
    return FakeStorage()


@pytest.fixture
def client(session_factory: sessionmaker[Session], storage_stub: FakeStorage) -> Iterator[TestClient]:
    """TestClient с SQLite-сессией и фейковым хранилищем."""
    app = create_app()

    def _session() -> Iterator[Session]:
        with session_factory() as db:
            yield db

    app.dependency_overrides[get_sync_session] = _session
    app.dependency_overrides[get_export_storage] = lambda: storage_stub
    yield TestClient(app)


def _seed(session_factory: sessionmaker[Session], *, cards: int = 2) -> str:
    with session_factory() as db:
        job = ProcessingJob()
        db.add(job)
        db.flush()
        for index in range(cards):
            card = ProductCard(
                card_id=uuid4(),
                version=1,
                fingerprint=f"fp{index}",
                processing_job_id=job.id,
                approval_status="APPROVED",
                category_code="tools" if index == 0 else None,
                payload={"brand_name": "ACME", "price": {"amount": "10"}},
            )
            db.add(card)
            db.flush()
            db.add(ProductCardLocale(product_card_id=card.id, locale="en", title=f"=Drill {index}", description="d"))
        db.commit()
        return str(job.id)


def test_create_list_get_download_and_idempotency(
    client: TestClient, session_factory: sessionmaker[Session], storage_stub: FakeStorage
) -> None:
    """Полный цикл API: 201 при первом экспорте, 200 и те же id при повторе."""
    job_id = _seed(session_factory)
    body = {
        "job_id": job_id,
        "fx_rates": [
            {"base_currency": "USD", "quote_currency": "EUR", "rate": "0.9", "as_of": "2026-12-07", "source": "ecb"}
        ],
    }
    created = client.post("/api/v1/exports", json=body)
    assert created.status_code == 201
    data = created.json()
    assert data["reused"] is False
    assert [a["format"] for a in data["artifacts"]] == ["JSON", "CSV"]
    assert data["artifacts"][0]["metadata"]["fx_rates"][0]["rate"] == "0.9"
    assert len(storage_stub.objects) == 2

    again = client.post("/api/v1/exports", json=body)
    assert again.status_code == 200
    assert again.json()["reused"] is True
    assert [a["id"] for a in again.json()["artifacts"]] == [a["id"] for a in data["artifacts"]]
    assert len(storage_stub.objects) == 2

    listing = client.get("/api/v1/exports", params={"job_id": job_id})
    assert listing.status_code == 200
    assert {a["id"] for a in listing.json()} == {a["id"] for a in data["artifacts"]}

    artifact = data["artifacts"][1]
    meta = client.get(f"/api/v1/exports/{artifact['id']}")
    assert meta.status_code == 200
    assert meta.json()["content_sha256"] == artifact["content_sha256"]

    download = client.get(f"/api/v1/exports/{artifact['id']}/download")
    assert download.status_code == 200
    assert download.json()["download_url"].startswith("https://s3.test/exports/")
    assert download.json()["content_sha256"] == artifact["content_sha256"]


def test_csv_artifact_in_storage_is_formula_safe(
    client: TestClient, session_factory: sessionmaker[Session], storage_stub: FakeStorage
) -> None:
    """Заголовок '=Drill' из карточки не попадает в CSV в виде формулы."""
    job_id = _seed(session_factory, cards=1)
    client.post("/api/v1/exports", json={"job_id": job_id})
    csv_text = next(v for k, v in storage_stub.objects.items() if k.endswith(".csv")).decode("utf-8-sig")
    assert "'=Drill 0" in csv_text
    assert ",=Drill" not in csv_text


@pytest.mark.parametrize(
    ("body", "status", "code"),
    [
        ({"job_id": str(uuid4())}, 404, "JOB_NOT_FOUND"),
        ({"job_id": "SEEDED", "mapping_code": "nope"}, 404, "MAPPING_NOT_FOUND"),
        ({"job_id": "SEEDED", "mapping_code": "../../etc/passwd"}, 404, "MAPPING_NOT_FOUND"),
    ],
)
def test_create_errors(
    client: TestClient, session_factory: sessionmaker[Session], body: dict[str, str], status: int, code: str
) -> None:
    """Отсутствующие задача и mapping возвращают структурированные ошибки."""
    if body["job_id"] == "SEEDED":
        body["job_id"] = _seed(session_factory)
    response = client.post("/api/v1/exports", json=body)
    assert response.status_code == status
    assert response.json()["error"]["code"] == code


def test_create_without_cards_conflict(client: TestClient, session_factory: sessionmaker[Session]) -> None:
    """Экспорт задачи без карточек отклоняется кодом 409."""
    response = client.post("/api/v1/exports", json={"job_id": _seed(session_factory, cards=0)})
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "EXPORT_NO_CARDS"


def test_invalid_mapping_file_returns_422(
    client: TestClient, session_factory: sessionmaker[Session], tmp_path: Path
) -> None:
    """Некорректный mapping-файл даёт 422 MAPPING_INVALID."""
    (tmp_path / "bad.yaml").write_text("code: bad\n", encoding="utf-8")
    client.app.dependency_overrides[get_settings] = lambda: Settings(export_mappings_dir=str(tmp_path))  # type: ignore[attr-defined]
    response = client.post("/api/v1/exports", json={"job_id": _seed(session_factory), "mapping_code": "bad"})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "MAPPING_INVALID"


def test_artifact_not_found(client: TestClient) -> None:
    """Неизвестный артефакт — 404."""
    for suffix in ("", "/download"):
        response = client.get(f"/api/v1/exports/{uuid4()}{suffix}")
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "EXPORT_ARTIFACT_NOT_FOUND"


def test_get_export_storage_builds_s3_adapter() -> None:
    """Зависимость собирает адаптер S3 по настройкам без сетевых вызовов."""
    storage = get_export_storage(Settings(s3_storage_bucket="bkt"))
    assert storage.__class__.__name__ == "S3ExportStorage"


def test_repo_mapping_dir_exists() -> None:
    """Каталог шаблонов mapping присутствует в репозитории."""
    assert (REPO_ROOT / "configs" / "marketplace_mappings" / "default_ebay_sandbox.yaml").is_file()
