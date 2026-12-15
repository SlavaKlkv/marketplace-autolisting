"""Интеграционные unit-тесты VLM-этапа в `continue_after_parse`."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from pytest import MonkeyPatch
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.models import AIUsageRecord, ProcessingIssue, ProcessingJob, Product, ProductCard, SourceDocument
from app.services.job_pipeline import continue_after_parse


def test_pipeline_uses_vlm_for_scanned_pdf_and_records_budget(
    session: Session,
    seed_pdf_job: Callable[..., tuple[ProcessingJob, SourceDocument]],
    monkeypatch: MonkeyPatch,
) -> None:
    """Для PDF без текста при наличии API-ключа вызывается VLM и резервируется AIUsageRecord."""
    job, document = seed_pdf_job(page_count=1, filename="sofa.pdf", sha_char="c", budget="5", size_bytes=128)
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
    assert settings.vlm_primary_model == "nvidia/nemotron-3.5-super-vl:free"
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
    assert session.execute(select(ProcessingIssue).where(ProcessingIssue.scope_type != "product")).scalars().all() == []


def test_pipeline_processes_more_than_ten_vlm_pages_without_truncation(
    session: Session,
    seed_pdf_job: Callable[..., tuple[ProcessingJob, SourceDocument]],
    monkeypatch: MonkeyPatch,
) -> None:
    """Каталог с >10 сканированными страницами обрабатывается целиком без VLM_PAGE_LIMIT_TRUNCATED."""
    job, document = seed_pdf_job(page_count=12)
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
    result = continue_after_parse(session, settings, job_id=job.id, document_id=document.id, content=b"%PDF-1.4")
    session.commit()

    assert seen_pages == list(range(1, 13))
    assert result.cards == 12
    issues = session.execute(select(ProcessingIssue).where(ProcessingIssue.scope_type != "product")).scalars().all()
    assert [issue.code for issue in issues] == []


def test_pipeline_vlm_circuit_breaker_stops_after_consecutive_failures(
    session: Session,
    seed_pdf_job: Callable[..., tuple[ProcessingJob, SourceDocument]],
    monkeypatch: MonkeyPatch,
) -> None:
    """При серии последовательных сбоев VLM срабатывает circuit breaker, сохраняя уже извлечённые товары."""
    job, document = seed_pdf_job(page_count=5)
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
    result = continue_after_parse(session, settings, job_id=job.id, document_id=document.id, content=b"%PDF-1.4")
    session.commit()

    assert result.cards == 1
    issues = (
        session.execute(
            select(ProcessingIssue).where(ProcessingIssue.scope_type != "product").order_by(ProcessingIssue.created_at)
        )
        .scalars()
        .all()
    )
    codes = [issue.code for issue in issues]
    assert codes == ["VLM_PAGE_EXTRACT_FAILED", "VLM_PAGE_EXTRACT_FAILED", "VLM_CIRCUIT_BREAKER_OPEN"]
    assert issues[-1].retryable is True


def test_pipeline_vlm_time_budget_stops_and_preserves_partial_rows(
    session: Session,
    seed_pdf_job: Callable[..., tuple[ProcessingJob, SourceDocument]],
    monkeypatch: MonkeyPatch,
) -> None:
    """При превышении тайм-бюджета этапа VLM цикл прерывается с сохранением уже обработанных страниц."""
    job, document = seed_pdf_job(page_count=4)
    monkeypatch.setattr(
        "app.services.job_pipeline.vlm_extract.iter_pdf_pages_jpeg",
        lambda _b, *, page_numbers, **_kw: ((p, b"\xff\xd8\xff\xe0") for p in page_numbers),
    )

    # Патч time.monotonic глобален для модуля time — Redis/сокеты тоже его читают.
    # Двигаем часы только после успешной страницы VLM, а не на каждый вызов.
    clock = {"t": 100.0}
    monkeypatch.setattr("app.services.job_pipeline.vlm_extract.time.monotonic", lambda: clock["t"])

    class _SlowVLM:
        provider_name = "openrouter"

        def __init__(self, **_kwargs: Any) -> None:
            pass

        def extract_products_from_image(
            self, *_args: Any, page_number: int | None = None, **_kwargs: Any
        ) -> list[dict[str, Any]]:
            clock["t"] = 170.0
            return [{"title": f"Item {page_number}", "brand": "QIXIN"}]

    monkeypatch.setattr("app.services.job_pipeline.vlm_extract.OpenRouterVisionProvider", _SlowVLM)
    settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        openrouter_api_key="test-key",
        openrouter_text_model="",
        vlm_stage_max_seconds=60,
        redis_url="",
    )
    result = continue_after_parse(session, settings, job_id=job.id, document_id=document.id, content=b"%PDF-1.4")
    session.commit()

    assert result.cards == 1
    issues = session.execute(select(ProcessingIssue).where(ProcessingIssue.scope_type != "product")).scalars().all()
    assert [issue.code for issue in issues] == ["VLM_TIME_BUDGET_EXCEEDED"]
    assert issues[0].retryable is True
    assert result.needs_vlm_resume is True


def test_pipeline_resumes_incomplete_vlm_from_checkpoint(
    session: Session,
    seed_pdf_job: Callable[..., tuple[ProcessingJob, SourceDocument]],
    monkeypatch: MonkeyPatch,
) -> None:
    """Повторный вызов continue_after_parse пропускает уже завершённые страницы и добирает остаток."""
    job, document = seed_pdf_job(page_count=3)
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

    clock = {"t": 100.0}
    monkeypatch.setattr("app.services.job_pipeline.vlm_extract.time.monotonic", lambda: clock["t"])

    class _BudgetVLM(_FakeVLM):
        def extract_products_from_image(
            self, *_args: Any, page_number: int | None = None, **_kwargs: Any
        ) -> list[dict[str, Any]]:
            products = super().extract_products_from_image(*_args, page_number=page_number, **_kwargs)
            clock["t"] = 170.0
            return products

    monkeypatch.setattr("app.services.job_pipeline.vlm_extract.OpenRouterVisionProvider", _BudgetVLM)

    first_settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        openrouter_api_key="test-key",
        openrouter_text_model="",
        vlm_stage_max_seconds=60,
        pipeline_max_cards=0,
        redis_url="",
    )
    first_result = continue_after_parse(
        session, first_settings, job_id=job.id, document_id=document.id, content=b"%PDF-1.4"
    )
    session.commit()
    assert first_result.cards == 1
    assert first_result.needs_vlm_resume is True
    assert seen_pages == [1]

    clock["t"] = 200.0
    monkeypatch.setattr("app.services.job_pipeline.vlm_extract.OpenRouterVisionProvider", _FakeVLM)

    second_settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        openrouter_api_key="test-key",
        openrouter_text_model="",
        vlm_stage_max_seconds=1200,
        pipeline_max_cards=0,
        redis_url="",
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


def test_pipeline_max_cards_zero_keeps_all_rows(
    session: Session,
    seed_pdf_job: Callable[..., tuple[ProcessingJob, SourceDocument]],
    monkeypatch: MonkeyPatch,
) -> None:
    """При pipeline_max_cards=0 карточки создаются для всех извлечённых товаров без обрезки."""
    job, document = seed_pdf_job(page_count=55)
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
    result = continue_after_parse(session, settings, job_id=job.id, document_id=document.id, content=b"%PDF-1.4")
    session.commit()
    assert result.cards == 55
