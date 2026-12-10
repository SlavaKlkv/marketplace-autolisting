"""Unit-тесты VLM-провайдера (`OpenRouterVisionProvider`) и его интеграции в pipeline."""

from __future__ import annotations

from decimal import Decimal
import json
from typing import Any
from unittest.mock import MagicMock

import httpx
from pytest import MonkeyPatch
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.config import Settings
from app.models import AIUsageRecord, Base, DocumentBlock, ProcessingIssue, ProcessingJob, ProductCard, SourceDocument
from app.providers.vlm import (
    OpenRouterVisionProvider,
    _clean_vlm_product,
    iter_pdf_pages_jpeg,
    render_pdf_pages_jpeg,
)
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

    monkeypatch.setattr(
        "app.services.job_pipeline.vlm_extract.iter_pdf_pages_jpeg",
        lambda *_a, **_kw: iter([(1, b"\xff\xd8\xff\xe0")]),
    )

    class _FakeVLM:
        provider_name = "openrouter"

        def __init__(self, **_kwargs: Any) -> None:
            pass

        def extract_products_from_image(self, *_args: Any, **_kwargs: Any) -> list[dict[str, Any]]:
            return [{"title": "Green Sofa", "brand": "QIXIN", "color": "Green", "category": "Sofas"}]

    monkeypatch.setattr("app.services.job_pipeline.vlm_extract.OpenRouterVisionProvider", _FakeVLM)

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


def _create_memory_session() -> tuple[Any, Session]:
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        poolclass=StaticPool,
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(engine, expire_on_commit=False)
    return engine, factory()


def _seed_pdf_job(session: Session, *, page_count: int) -> tuple[ProcessingJob, SourceDocument]:
    job = ProcessingJob(
        workflow_status=WorkflowStatus.PROCESSING.value,
        max_ai_budget=Decimal("50"),
        ai_budget_currency="USD",
    )
    session.add(job)
    session.flush()
    document = SourceDocument(
        processing_job_id=job.id,
        original_filename="catalog.pdf",
        content_sha256="d" * 64,
        storage_key="quarantine/catalog.pdf",
        size_bytes=512,
        scan_status="CLEAN",
        source_metadata_raw={},
    )
    session.add(document)
    session.flush()
    for page in range(1, page_count + 1):
        session.add(
            DocumentBlock(
                source_document_id=document.id,
                block_family="page",
                block_type="pdf_page",
                source_locator=f"catalog.pdf:page={page}",
                reading_order=page,
                raw_content="",
                metadata_json={"page_number": page},
            )
        )
    session.commit()
    return job, document


def test_iter_pdf_pages_jpeg_streams_pages_and_respects_bounds() -> None:
    """Потоковый рендер отдаёт выбранные страницы по одной и пропускает несуществующие номера."""
    import pymupdf

    doc = pymupdf.open()
    for idx in range(3):
        page = doc.new_page()
        page.insert_text((72, 72), f"Page {idx + 1}")
    pdf_bytes = doc.tobytes()
    doc.close()

    gen = iter_pdf_pages_jpeg(pdf_bytes, page_numbers=[1, 99, 3], dpi=72, jpg_quality=60)
    first_page, first_bytes = next(gen)
    assert first_page == 1
    assert first_bytes.startswith(b"\xff\xd8")
    rest = list(gen)
    assert len(rest) == 1
    assert rest[0][0] == 3
    assert rest[0][1].startswith(b"\xff\xd8")

    rendered_dict = render_pdf_pages_jpeg(pdf_bytes, page_numbers=[2], dpi=72)
    assert list(rendered_dict.keys()) == [2]


def test_vlm_provider_close_respects_external_client() -> None:
    """Контекстный менеджер закрывает только внутренний httpx.Client, не трогая внешний."""
    external = MagicMock(spec=httpx.Client)
    with OpenRouterVisionProvider(api_key="k", primary_model="m", client=external):
        pass
    external.close.assert_not_called()

    internal_provider = OpenRouterVisionProvider(api_key="k", primary_model="m")
    internal_client = MagicMock(spec=httpx.Client)
    internal_provider._client = internal_client
    with internal_provider:
        pass
    internal_client.close.assert_called_once()


def test_pipeline_processes_more_than_ten_vlm_pages_without_truncation(monkeypatch: MonkeyPatch) -> None:
    """Каталог с >10 сканированными страницами обрабатывается целиком без VLM_PAGE_LIMIT_TRUNCATED."""
    engine, session = _create_memory_session()
    try:
        with session:
            job, document = _seed_pdf_job(session, page_count=12)
            monkeypatch.setattr(
                "app.services.job_pipeline.vlm_extract.iter_pdf_pages_jpeg",
                lambda _b, *, page_numbers, **_kw: ((p, b"\xff\xd8\xff\xe0") for p in page_numbers),
            )

            seen_pages: list[int | None] = []

            class _FakeVLM:
                provider_name = "openrouter"

                def __init__(self, **_kwargs: Any) -> None:
                    pass

                def extract_products_from_image(
                    self, *_args: Any, page_number: int | None = None, **_kwargs: Any
                ) -> list[dict[str, Any]]:
                    seen_pages.append(page_number)
                    return [{"title": f"Chair {page_number}", "brand": "QIXIN"}]

            monkeypatch.setattr("app.services.job_pipeline.vlm_extract.OpenRouterVisionProvider", _FakeVLM)
            settings = Settings(
                _env_file=None,  # type: ignore[call-arg]
                openrouter_api_key="test-key",
                openrouter_text_model="",
                pipeline_max_cards=50,
            )
            result = continue_after_parse(
                session, settings, job_id=job.id, document_id=document.id, content=b"%PDF-1.4"
            )
            session.commit()

            assert seen_pages == list(range(1, 13))
            assert result.cards == 12
            issues = session.execute(select(ProcessingIssue)).scalars().all()
            assert [issue.code for issue in issues] == []
    finally:
        engine.dispose()


def test_pipeline_vlm_circuit_breaker_stops_after_consecutive_failures(monkeypatch: MonkeyPatch) -> None:
    """При серии последовательных сбоев VLM срабатывает circuit breaker, сохраняя уже извлечённые товары."""
    engine, session = _create_memory_session()
    try:
        with session:
            job, document = _seed_pdf_job(session, page_count=5)
            monkeypatch.setattr(
                "app.services.job_pipeline.vlm_extract.iter_pdf_pages_jpeg",
                lambda _b, *, page_numbers, **_kw: ((p, b"\xff\xd8\xff\xe0") for p in page_numbers),
            )

            class _FlakyVLM:
                provider_name = "openrouter"

                def __init__(self, **_kwargs: Any) -> None:
                    pass

                def extract_products_from_image(
                    self, *_args: Any, page_number: int | None = None, **_kwargs: Any
                ) -> list[dict[str, Any]]:
                    if page_number == 1:
                        return [{"title": "Sofa 1", "brand": "QIXIN"}]
                    raise RuntimeError("timeout")

            monkeypatch.setattr("app.services.job_pipeline.vlm_extract.OpenRouterVisionProvider", _FlakyVLM)
            settings = Settings(
                _env_file=None,  # type: ignore[call-arg]
                openrouter_api_key="test-key",
                openrouter_text_model="",
                vlm_max_consecutive_failures=2,
            )
            result = continue_after_parse(
                session, settings, job_id=job.id, document_id=document.id, content=b"%PDF-1.4"
            )
            session.commit()

            assert result.cards == 1
            issues = session.execute(select(ProcessingIssue).order_by(ProcessingIssue.created_at)).scalars().all()
            codes = [issue.code for issue in issues]
            assert codes == ["VLM_PAGE_EXTRACT_FAILED", "VLM_PAGE_EXTRACT_FAILED", "VLM_CIRCUIT_BREAKER_OPEN"]
            assert issues[-1].retryable is True
    finally:
        engine.dispose()


def test_pipeline_vlm_time_budget_stops_and_preserves_partial_rows(monkeypatch: MonkeyPatch) -> None:
    """При превышении тайм-бюджета этапа VLM цикл прерывается с сохранением уже обработанных страниц."""
    engine, session = _create_memory_session()
    try:
        with session:
            job, document = _seed_pdf_job(session, page_count=4)
            monkeypatch.setattr(
                "app.services.job_pipeline.vlm_extract.iter_pdf_pages_jpeg",
                lambda _b, *, page_numbers, **_kw: ((p, b"\xff\xd8\xff\xe0") for p in page_numbers),
            )

            ticks = iter([100.0, 110.0, 170.0])
            monkeypatch.setattr("app.services.job_pipeline.vlm_extract.time.monotonic", lambda: next(ticks))

            class _SlowVLM:
                provider_name = "openrouter"

                def __init__(self, **_kwargs: Any) -> None:
                    pass

                def extract_products_from_image(
                    self, *_args: Any, page_number: int | None = None, **_kwargs: Any
                ) -> list[dict[str, Any]]:
                    return [{"title": f"Item {page_number}", "brand": "QIXIN"}]

            monkeypatch.setattr("app.services.job_pipeline.vlm_extract.OpenRouterVisionProvider", _SlowVLM)
            settings = Settings(
                _env_file=None,  # type: ignore[call-arg]
                openrouter_api_key="test-key",
                openrouter_text_model="",
                vlm_stage_max_seconds=60,
            )
            result = continue_after_parse(
                session, settings, job_id=job.id, document_id=document.id, content=b"%PDF-1.4"
            )
            session.commit()

            assert result.cards == 1
            issues = session.execute(select(ProcessingIssue)).scalars().all()
            assert [issue.code for issue in issues] == ["VLM_TIME_BUDGET_EXCEEDED"]
            assert issues[0].retryable is True
    finally:
        engine.dispose()
