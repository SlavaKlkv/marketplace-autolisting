"""Интеграционные тесты реального подключения модулей hardening к HTTP API и парсерам."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from io import BytesIO
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient
from openpyxl import Workbook
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.deps import get_sync_session
from app.main import create_app
from app.models import Base, ProcessingJob, ProductCard
from app.parsers.limits import ParserResourceLimits
from app.parsers.xlsx_parser import XlsxParser
from app.schemas.common import ComponentHealth, HealthResponse


@contextmanager
def _client_and_card() -> Iterator[tuple[TestClient, sessionmaker[Session], str]]:
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

    job_id = uuid4()
    card_id = uuid4()
    with factory() as session:
        session.add(ProcessingJob(id=job_id, workflow_status="READY_FOR_REVIEW", task_description="test"))
        session.add(
            ProductCard(
                id=uuid4(),
                processing_job_id=job_id,
                card_id=card_id,
                version=1,
                is_latest=True,
                approval_status="PENDING",
                fingerprint="fp-initial",
                payload={
                    "fields": {
                        "title": "Desk Lamp",
                        "description": "LED lamp",
                        "price": "25.00",
                        "currency": "USD",
                        "images": ["https://cdn.example.com/1.jpg"],
                    }
                },
            )
        )
        session.commit()

    app = create_app()

    def _override_session() -> Iterator[Session]:
        with factory() as session:
            yield session

    app.dependency_overrides[get_sync_session] = _override_session
    try:
        with TestClient(app) as client:
            yield client, factory, str(card_id)
    finally:
        engine.dispose()


def test_admin_diagnostics_endpoint_works() -> None:
    """GET /api/v1/admin/diagnostics возвращает 200 и санитизированный отчёт."""
    with _client_and_card() as (client, _, _):
        fake_health = HealthResponse(
            status="ok",
            environment="test",
            components={"postgres": ComponentHealth(status="ok", detail="connected")},
        )
        with patch("app.services.diagnostics.HealthCheckService.check", return_value=fake_health):
            resp = client.get("/api/v1/admin/diagnostics")
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "ok"
        assert "config" in data


def test_card_etag_if_match_preflight_and_bulk_preview_apply() -> None:
    """Сквозная проверка ETag/If-Match, /preflight и /bulk/preview -> /bulk/apply."""
    with _client_and_card() as (client, _, card_id):
        get_resp = client.get(f"/api/v1/cards/{card_id}")
        assert get_resp.status_code == 200
        etag = get_resp.headers.get("etag")
        assert etag is not None and "v1:" in etag

        stale_resp = client.patch(
            f"/api/v1/cards/{card_id}",
            json={"fields": {"title": "New Title"}},
            headers={"If-Match": '"v1:stale000000000000"'},
        )
        assert stale_resp.status_code == 409

        preflight_resp = client.get(f"/api/v1/cards/{card_id}/preflight")
        assert preflight_resp.status_code == 200
        assert preflight_resp.json()["status"] == "ok"

        preview_resp = client.post(
            "/api/v1/cards/bulk/preview",
            json={"patches": {card_id: {"title": "Updated Lamp"}}},
        )
        assert preview_resp.status_code == 200
        preview = preview_resp.json()
        assert preview["has_blocking_errors"] is False
        assert card_id in preview["expected_versions"]

        apply_resp = client.post(
            "/api/v1/cards/bulk/apply",
            json={
                "patches": {card_id: {"title": "Updated Lamp"}},
                "expected_versions": preview["expected_versions"],
                "actor": "tester",
            },
        )
        assert apply_resp.status_code == 200
        assert apply_resp.json()["applied_card_ids"] == [card_id]

        stale_apply = client.post(
            "/api/v1/cards/bulk/apply",
            json={
                "patches": {card_id: {"title": "Another Lamp"}},
                "expected_versions": preview["expected_versions"],
            },
        )
        assert stale_apply.status_code == 409


def test_xlsx_parser_auto_switches_to_streaming_mode() -> None:
    """XlsxParser автоматически переключается на потоковый парсер при превышении порога."""
    wb = Workbook()
    ws = wb.active
    assert ws is not None
    ws.append(["SKU", "Name"])
    ws.append(["X-1", "Kettle"])
    buf = BytesIO()
    wb.save(buf)

    parser = XlsxParser(
        ParserResourceLimits(max_file_size_bytes=10 * 1024 * 1024, max_pdf_pages=100),
        streaming_threshold_bytes=1,
    )
    blocks = parser.parse(
        buf.getvalue(),
        mime_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        source_name="big.xlsx",
    )
    assert len(blocks) == 1
    assert blocks[0].metadata["streaming"] == "true"
    assert "SKU: X-1 | Name: Kettle" in blocks[0].raw_content
