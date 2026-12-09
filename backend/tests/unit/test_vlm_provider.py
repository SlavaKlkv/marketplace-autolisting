"""Unit-тесты VLM-провайдера (`OpenRouterVisionProvider`) и его интеграции в pipeline."""

from __future__ import annotations

from decimal import Decimal
import json
from typing import Any

import httpx
from pytest import MonkeyPatch
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.config import Settings
from app.models import AIUsageRecord, Base, DocumentBlock, ProcessingIssue, ProcessingJob, ProductCard, SourceDocument
from app.providers.vlm import OpenRouterVisionProvider, _clean_vlm_product
from app.schemas.enums import WorkflowStatus
from app.services.job_pipeline import continue_after_parse


def _mock_client(handler: Any) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_clean_vlm_product_filters_invalid_price_and_missing_title() -> None:
    """Пустой title отбрасывается, невалидная цена сбрасывается, валюта без цены удаляется."""
    assert _clean_vlm_product("not-a-dict") is None
    assert _clean_vlm_product({"title": "   ", "price": "10"}) is None
    cleaned = _clean_vlm_product(
        {
            "title": "  Modern Sofa ",
            "price": "по запросу",
            "currency": "usd",
            "brand": "QIXIN",
            "model_code": "null",
        }
    )
    assert cleaned == {"title": "Modern Sofa", "brand": "QIXIN"}

    priced = _clean_vlm_product({"title": "Desk", "price": "199.5", "currency": "usd"})
    assert priced == {"title": "Desk", "price": "199.5", "currency": "USD"}


def test_vlm_provider_extracts_and_falls_back_to_spare_model() -> None:
    """При ошибке primary_model провайдер автоматически пробует fallback_model."""
    models_called: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        model = body["model"]
        models_called.append(model)
        if model == "primary-vl":
            return httpx.Response(503, json={"error": "overloaded"})
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "products": [
                                        {
                                            "title": "Yellow Sofa",
                                            "brand": "QIXIN",
                                            "color": "Yellow",
                                            "price": "",
                                        },
                                        {"title": ""},
                                    ]
                                }
                            )
                        }
                    }
                ]
            },
        )

    provider = OpenRouterVisionProvider(
        api_key="test-key",
        primary_model="primary-vl",
        fallback_model="fallback-vl",
        client=_mock_client(handler),
    )
    items = provider.extract_products_from_image(b"\xff\xd8\xff\xe0", filename="sofa.pdf", page_number=1)
    assert models_called == ["primary-vl", "fallback-vl"]
    assert provider.last_model_used == "fallback-vl"
    assert items == [{"title": "Yellow Sofa", "brand": "QIXIN", "color": "Yellow"}]


def test_pipeline_uses_vlm_for_scanned_pdf_and_records_budget(monkeypatch: MonkeyPatch) -> None:
    """Для PDF без текста при наличии API-ключа вызывается VLM и резервируется AIUsageRecord."""
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        poolclass=StaticPool,
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(engine, expire_on_commit=False)
    try:
        with factory() as session:
            _run_vlm_pipeline_case(session, monkeypatch)
    finally:
        engine.dispose()


def _run_vlm_pipeline_case(session: Session, monkeypatch: MonkeyPatch) -> None:
    job = ProcessingJob(
        workflow_status=WorkflowStatus.PROCESSING.value,
        max_ai_budget=Decimal("5"),
        ai_budget_currency="USD",
    )
    session.add(job)
    session.flush()
    document = SourceDocument(
        processing_job_id=job.id,
        original_filename="sofa.pdf",
        content_sha256="c" * 64,
        storage_key="quarantine/sofa.pdf",
        size_bytes=128,
        scan_status="CLEAN",
        source_metadata_raw={},
    )
    session.add(document)
    session.flush()
    session.add(
        DocumentBlock(
            source_document_id=document.id,
            block_family="page",
            block_type="pdf_page",
            source_locator="sofa.pdf:page=1",
            reading_order=0,
            raw_content="",
            metadata_json={"page_number": 1},
        )
    )
    session.commit()

    monkeypatch.setattr("app.services.job_pipeline.render_pdf_pages_jpeg", lambda *_a, **_kw: {1: b"\xff\xd8\xff\xe0"})

    class _FakeVLM:
        provider_name = "openrouter"

        def __init__(self, **_kwargs: Any) -> None:
            pass

        def extract_products_from_image(self, *_args: Any, **_kwargs: Any) -> list[dict[str, Any]]:
            return [{"title": "Green Sofa", "brand": "QIXIN", "color": "Green", "category": "Sofas"}]

    monkeypatch.setattr("app.services.job_pipeline.OpenRouterVisionProvider", _FakeVLM)

    settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        openrouter_api_key="test-key",
        openrouter_text_model="",
        vlm_primary_model="nvidia/nemotron-3.5-super-vl:free",
        pipeline_max_cards=10,
    )
    result = continue_after_parse(session, settings, job_id=job.id, document_id=document.id, content=b"%PDF-1.4")
    session.commit()

    assert result.cards == 1
    card = session.execute(select(ProductCard).where(ProductCard.is_latest.is_(True))).scalar_one()
    payload = card.payload or {}
    assert payload.get("price") is None
    assert payload["facts"]["brand"] == "QIXIN"
    assert payload["facts"]["color"] == "Green"
    assert "Green Sofa" in payload["fields"]["title"]
    assert session.execute(select(AIUsageRecord)).scalar_one().operation == "vlm_catalog_extract"
    assert session.execute(select(ProcessingIssue)).scalars().all() == []
