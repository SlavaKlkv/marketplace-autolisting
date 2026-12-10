"""Unit-тесты VLM-провайдера (`OpenRouterVisionProvider`) и его интеграции в pipeline."""

from __future__ import annotations

from decimal import Decimal
import json
import threading
from typing import Any
from unittest.mock import MagicMock

import httpx
from pytest import MonkeyPatch
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.config import Settings
from app.models import (
    AIUsageRecord,
    Base,
    DocumentBlock,
    ProcessingIssue,
    ProcessingJob,
    Product,
    ProductCard,
    SourceDocument,
)
from app.providers.vlm import (
    AIMDThrottle,
    GeminiVisionProvider,
    ModelCooldownTracker,
    OpenRouterFreeModelDiscovery,
    OpenRouterVisionProvider,
    ResilientVisionRouter,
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
        pipeline_max_cards=10,
    )
    assert settings.vlm_primary_model == "gemini-4-hydrogen"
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
            assert result.needs_vlm_resume is True
    finally:
        engine.dispose()


def test_gemini_vision_provider_extracts_products_and_handles_errors() -> None:
    """GeminiVisionProvider отправляет inline_data, парсит JSON и отклоняет битые ответы."""
    captured: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["api_key"] = request.headers.get("x-goog-api-key")
        captured["body"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {
                                    "text": json.dumps(
                                        {"products": [{"title": "Oak Table", "price": "150", "currency": "eur"}]}
                                    )
                                }
                            ]
                        }
                    }
                ]
            },
        )

    with GeminiVisionProvider(
        api_key="gemini-key",
        model="gemini-4-hydrogen",
        client=_mock_client(handler),
    ) as provider:
        items = provider.extract_products_from_image(b"\xff\xd8\xff\xe0", filename="cat.pdf", page_number=2)

    assert captured["url"].endswith("/models/gemini-4-hydrogen:generateContent")
    assert captured["api_key"] == "gemini-key"
    assert items == [{"title": "Oak Table", "price": "150", "currency": "EUR"}]
    assert provider.last_model_used == "gemini-4-hydrogen"

    bad_provider = GeminiVisionProvider(
        api_key="gemini-key",
        client=_mock_client(lambda _req: httpx.Response(200, json={"candidates": []})),
    )
    try:
        bad_provider.extract_products_from_image(b"\xff\xd8\xff\xe0")
        raise AssertionError("Expected ValueError for empty candidates")
    except ValueError:
        pass


def test_openrouter_free_model_discovery_filters_and_caches() -> None:
    """Discovery выбирает только бесплатные модели с image-входом и кэширует результат по TTL."""
    calls = 0

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(
            200,
            json={
                "data": [
                    {
                        "id": "paid/vl-model",
                        "architecture": {"input_modalities": ["text", "image"]},
                        "pricing": {"prompt": "0.001", "completion": "0.002"},
                    },
                    {
                        "id": "free/text-only:free",
                        "architecture": {"input_modalities": ["text"]},
                        "pricing": {"prompt": "0", "completion": "0"},
                    },
                    {
                        "id": "openrouter/free",
                        "architecture": {"input_modalities": ["text", "image"]},
                        "pricing": {"prompt": "0", "completion": "0"},
                    },
                    {
                        "id": "google/lyria-3-pro-preview",
                        "architecture": {"input_modalities": ["text", "image"], "output_modalities": ["audio"]},
                        "pricing": {"prompt": "0", "completion": "0"},
                    },
                    {
                        "id": "qwen/qwen-vl-free:free",
                        "architecture": {"input_modalities": ["text", "image"], "output_modalities": ["text"]},
                        "pricing": {"prompt": "0", "completion": "0"},
                    },
                ]
            },
        )

    discovery = OpenRouterFreeModelDiscovery(
        api_key="or-key",
        cache_seconds=300,
        client=_mock_client(handler),
    )
    first = discovery.list_free_vision_models()
    second = discovery.list_free_vision_models()
    assert first == ["qwen/qwen-vl-free:free"]
    assert second == ["qwen/qwen-vl-free:free"]
    assert calls == 1


def test_model_cooldown_tracker_and_aimd_throttle() -> None:
    """Cooldown различает таймаут и обычный сбой; AIMD режет ёмкость при 429 и растит после серии успехов."""
    tracker = ModelCooldownTracker(cooldown_seconds=10.0, timeout_cooldown_seconds=50.0)
    assert tracker.mark_failed("gemini:gemini-4-hydrogen") == 10.0
    assert tracker.is_cooling_down("gemini:gemini-4-hydrogen")
    assert tracker.mark_failed("openrouter:m", is_timeout=True) == 50.0
    assert tracker.remaining("openrouter:m") > 10.0
    tracker.mark_success("gemini:gemini-4-hydrogen")
    assert not tracker.is_cooling_down("gemini:gemini-4-hydrogen")

    throttle = AIMDThrottle(max_concurrency=4, min_concurrency=1, increase_after_successes=5)
    assert throttle.current_limit == 4
    assert throttle.record_rate_limited() == 2
    assert throttle.record_rate_limited() == 1
    for _ in range(4):
        assert throttle.record_success() == 1
    assert throttle.record_success() == 2


def test_resilient_vision_router_priority_fallback_cooldown_and_auto_free() -> None:
    """Роутер обходит модели строго по приоритету, затем найденную free-модель и openrouter/free."""
    call_sequence: list[str] = []

    def gemini_handler(request: httpx.Request) -> httpx.Response:
        model = str(request.url).split("/models/")[1].split(":")[0]
        call_sequence.append(f"gemini:{model}")
        if model == "gemini-4-hydrogen":
            return httpx.Response(429, json={"error": "rate_limit"}, headers={"Retry-After": "15"})
        return httpx.Response(503, json={"error": "unavailable"})

    def openrouter_handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        model = body["model"]
        call_sequence.append(f"openrouter:{model}")
        if model == "openrouter/free":
            return httpx.Response(
                200,
                json={"choices": [{"message": {"content": json.dumps({"products": [{"title": "Auto Sofa"}]})}}]},
            )
        return httpx.Response(502, json={"error": "bad gateway"})

    def models_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "data": [
                    {
                        "id": "vendor/free-vision:free",
                        "architecture": {"input_modalities": ["text", "image"]},
                        "pricing": {"prompt": "0", "completion": "0"},
                    }
                ]
            },
        )

    settings = Settings(_env_file=None)  # type: ignore[call-arg]
    with ResilientVisionRouter(
        gemini_api_key="g-key",
        openrouter_api_key="or-key",
        model_priority=settings.vlm_model_priority,
        gemini_provider=GeminiVisionProvider(api_key="g-key", client=_mock_client(gemini_handler)),
        openrouter_provider=OpenRouterVisionProvider(
            api_key="or-key", primary_model="m", client=_mock_client(openrouter_handler)
        ),
        discovery=OpenRouterFreeModelDiscovery(api_key="or-key", client=_mock_client(models_handler)),
    ) as router:
        items = router.extract_products_from_image(b"\xff\xd8\xff\xe0")
        assert items == [{"title": "Auto Sofa"}]
        assert router.last_provider_used == "openrouter"
        assert router.last_model_used == "openrouter/free"
        assert call_sequence == [
            "gemini:gemini-4-hydrogen",
            "gemini:gemini-3.8-flash",
            "openrouter:nvidia/nemotron-3.5-super-vl:free",
            "gemini:gemini-3.5-flash-lite",
            "openrouter:nvidia/nemotron-3-nano-omni-30b-a3b-reasoning:free",
            "openrouter:vendor/free-vision:free",
            "openrouter:openrouter/free",
        ]
        # На следующем вызове упавшие модели в cooldown, поэтому роутер сразу бьёт в openrouter/free
        call_sequence.clear()
        items_second = router.extract_products_from_image(b"\xff\xd8\xff\xe0")
        assert items_second == [{"title": "Auto Sofa"}]
        assert call_sequence == ["openrouter:openrouter/free"]


def test_pipeline_resumes_incomplete_vlm_from_checkpoint(monkeypatch: MonkeyPatch) -> None:
    """Повторный вызов continue_after_parse пропускает уже завершённые страницы и добирает остаток."""
    engine, session = _create_memory_session()
    try:
        with session:
            job, document = _seed_pdf_job(session, page_count=3)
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

            first_ticks = iter([100.0, 110.0, 170.0])
            monkeypatch.setattr("app.services.job_pipeline.vlm_extract.time.monotonic", lambda: next(first_ticks))

            first_settings = Settings(
                _env_file=None,  # type: ignore[call-arg]
                openrouter_api_key="test-key",
                openrouter_text_model="",
                vlm_stage_max_seconds=60,
                pipeline_max_cards=0,
            )
            first_result = continue_after_parse(
                session, first_settings, job_id=job.id, document_id=document.id, content=b"%PDF-1.4"
            )
            session.commit()
            assert first_result.cards == 1
            assert first_result.needs_vlm_resume is True
            assert seen_pages == [1]

            second_ticks = iter([200.0, 205.0, 210.0])
            monkeypatch.setattr("app.services.job_pipeline.vlm_extract.time.monotonic", lambda: next(second_ticks))

            second_settings = Settings(
                _env_file=None,  # type: ignore[call-arg]
                openrouter_api_key="test-key",
                openrouter_text_model="",
                vlm_stage_max_seconds=1200,
                pipeline_max_cards=0,
            )
            second_result = continue_after_parse(
                session, second_settings, job_id=job.id, document_id=document.id, content=b"%PDF-1.4"
            )
            session.commit()

            assert seen_pages == [1, 2, 3]
            assert second_result.needs_vlm_resume is False
            assert second_result.cards == 2
            products = session.execute(select(Product).where(Product.processing_job_id == job.id)).scalars().all()
            cards = (
                session.execute(
                    select(ProductCard).where(ProductCard.processing_job_id == job.id, ProductCard.is_latest.is_(True))
                )
                .scalars()
                .all()
            )
            assert len(products) == 3
            assert len(cards) == 3
    finally:
        engine.dispose()


def test_pipeline_max_cards_zero_keeps_all_rows(monkeypatch: MonkeyPatch) -> None:
    """При pipeline_max_cards=0 карточки создаются для всех извлечённых товаров без обрезки."""
    engine, session = _create_memory_session()
    try:
        with session:
            job, document = _seed_pdf_job(session, page_count=55)
            monkeypatch.setattr(
                "app.services.job_pipeline.vlm_extract.iter_pdf_pages_jpeg",
                lambda _b, *, page_numbers, **_kw: ((p, b"\xff\xd8\xff\xe0") for p in page_numbers),
            )

            class _FakeVLM:
                provider_name = "openrouter"

                def __init__(self, **_kwargs: Any) -> None:
                    pass

                def extract_products_from_image(
                    self, *_args: Any, page_number: int | None = None, **_kwargs: Any
                ) -> list[dict[str, Any]]:
                    return [{"title": f"Catalog Item {page_number}", "brand": "QIXIN"}]

            monkeypatch.setattr("app.services.job_pipeline.vlm_extract.OpenRouterVisionProvider", _FakeVLM)
            settings = Settings(
                _env_file=None,  # type: ignore[call-arg]
                openrouter_api_key="test-key",
                openrouter_text_model="",
                pipeline_max_cards=0,
            )
            result = continue_after_parse(
                session, settings, job_id=job.id, document_id=document.id, content=b"%PDF-1.4"
            )
            session.commit()
            assert result.cards == 55
    finally:
        engine.dispose()


def test_model_cooldown_progressive_backoff_and_cap() -> None:
    """Повторные сбои модели экспоненциально увеличивают cooldown до потолка max_cooldown_seconds."""
    tracker = ModelCooldownTracker(
        cooldown_seconds=30.0,
        timeout_cooldown_seconds=90.0,
        max_cooldown_seconds=120.0,
    )
    assert tracker.mark_failed("gemini:gemini-4-hydrogen") == 30.0
    assert tracker.mark_failed("gemini:gemini-4-hydrogen") == 60.0
    assert tracker.mark_failed("gemini:gemini-4-hydrogen") == 120.0
    assert tracker.mark_failed("gemini:gemini-4-hydrogen") == 120.0
    tracker.mark_success("gemini:gemini-4-hydrogen")
    assert tracker.mark_failed("gemini:gemini-4-hydrogen") == 30.0


def test_resilient_router_half_open_single_flight_recovery(monkeypatch: MonkeyPatch) -> None:
    """После cooldown ровно 1 поток пробует старшую модель (half-open), а при успехе трафик возвращается на неё."""
    clock = [100.0]
    monkeypatch.setattr("app.providers.vlm.resilience.time.monotonic", lambda: clock[0])

    primary_fail = True
    probe_entered = threading.Event()
    allow_probe_finish = threading.Event()
    calls: list[str] = []

    def gemini_handler(request: httpx.Request) -> httpx.Response:
        model = str(request.url).split("/models/")[1].split(":")[0]
        calls.append(model)
        if model == "gemini-4-hydrogen":
            if primary_fail:
                return httpx.Response(503, json={"error": "temporary"})
            probe_entered.set()
            allow_probe_finish.wait(timeout=2.0)
            return httpx.Response(
                200,
                json={"candidates": [{"content": {"parts": [{"text": json.dumps({"products": [{"title": "H4"}]})}]}}]},
            )
        return httpx.Response(
            200,
            json={"candidates": [{"content": {"parts": [{"text": json.dumps({"products": [{"title": "F38"}]})}]}}]},
        )

    with ResilientVisionRouter(
        gemini_api_key="g-key",
        model_priority="gemini:gemini-4-hydrogen,gemini:gemini-3.8-flash",
        discover_free=False,
        auto_free_fallback=False,
        cooldown_seconds=20.0,
        gemini_provider=GeminiVisionProvider(api_key="g-key", client=_mock_client(gemini_handler)),
    ) as router:
        # 1. Старшая модель падает -> срабатывает запасная, старшая уходит в cooldown на 20 с
        res1 = router.extract_products_from_image(b"\xff\xd8\xff\xe0")
        assert res1 == [{"title": "F38"}]
        assert calls == ["gemini-4-hydrogen", "gemini-3.8-flash"]

        # 2. В течение cooldown старшая не тревожится
        calls.clear()
        clock[0] = 110.0
        res2 = router.extract_products_from_image(b"\xff\xd8\xff\xe0")
        assert res2 == [{"title": "F38"}]
        assert calls == ["gemini-3.8-flash"]

        # 3. Cooldown истёк -> поток 1 начинает half-open пробу старшей, поток 2 параллельно идёт на запасную
        calls.clear()
        primary_fail = False
        clock[0] = 125.0

        probe_result: list[list[dict[str, Any]]] = []

        def _run_probe() -> None:
            probe_result.append(router.extract_products_from_image(b"\xff\xd8\xff\xe0"))

        t1 = threading.Thread(target=_run_probe)
        t1.start()
        assert probe_entered.wait(timeout=2.0)

        res_concurrent = router.extract_products_from_image(b"\xff\xd8\xff\xe0")
        assert res_concurrent == [{"title": "F38"}]
        allow_probe_finish.set()
        t1.join(timeout=2.0)
        assert probe_result == [[{"title": "H4"}]]
        assert sorted(calls) == ["gemini-3.8-flash", "gemini-4-hydrogen"]

        # 4. Старшая модель восстановлена и обслуживает весь дальнейший трафик
        calls.clear()
        res_recovered = router.extract_products_from_image(b"\xff\xd8\xff\xe0")
        assert res_recovered == [{"title": "H4"}]
        assert calls == ["gemini-4-hydrogen"]
