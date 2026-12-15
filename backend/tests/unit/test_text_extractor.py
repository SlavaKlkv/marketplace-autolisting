"""Unit-тесты для извлечения товаров из не-табличных текстовых блоков и произвольных атрибутов."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.agents.card_content.generators import attributes_from_facts
from app.agents.text_extractor import collect_text_blocks, extract_rows_from_text_blocks
from app.config import Settings
from app.models import Base, DocumentBlock, ProcessingJob, ProductCard, SourceDocument
from app.providers.text_router import ProviderCycleExhausted
from app.schemas.enums import WorkflowStatus
from app.services.job_pipeline import continue_after_parse


def test_collect_text_blocks_filters_and_truncates() -> None:
    blocks: list[dict[str, Any]] = [
        {"block_family": "table", "block_type": "cell", "raw_content": "табличная ячейка"},
        {"block_family": "text", "block_type": "paragraph", "raw_content": "   "},
        {"block_family": "text", "block_type": "paragraph", "raw_content": "Первая строка"},
        {"block_family": "text", "block_type": "slide", "raw_content": "Вторая строка каталога"},
        {"block_family": "text", "block_type": "paragraph", "raw_content": "Третья строка"},
    ]

    assert collect_text_blocks(blocks, max_chars=20) == "Первая строка\nВторая"
    assert collect_text_blocks([]) == ""


def test_extract_rows_from_text_blocks_parses_arbitrary_attributes() -> None:
    blocks = [{"block_family": "text", "block_type": "document", "raw_content": "Светильник 36W IP65, 25 USD"}]

    class _FakeTextProvider:
        provider_name = "fake"

        def generate_structured(self, *, prompt: str, schema_name: str, payload: dict[str, Any]) -> dict[str, Any]:
            assert schema_name == "ExtractedTextProducts"
            assert '{"items":' in prompt
            assert payload["max_items"] == 2
            return {
                "items": [
                    "not-a-dict",
                    {"description": "без названия и кода — пропуск"},
                    {
                        "title": "Светильник LED",
                        "brand": "QIXIN",
                        "price": 25,
                        "currency": "USD",
                        "attributes": {"Мощность": "36W", "Степень защиты": "IP65", "empty": ""},
                        "Страна": "Китай",
                        "flag": True,
                    },
                    {"model_code": "QX-20", "attributes": {"Цвет": "белый"}},
                    {"title": "Лишний третий товар"},
                ]
            }

    rows = extract_rows_from_text_blocks(blocks, provider=_FakeTextProvider(), max_items=2)
    assert rows == [
        {
            "title": "Светильник LED",
            "brand": "QIXIN",
            "price": "25",
            "currency": "USD",
            "Мощность": "36W",
            "Степень защиты": "IP65",
            "Страна": "Китай",
        },
        {
            "model_code": "QX-20",
            "Цвет": "белый",
        },
    ]
    assert extract_rows_from_text_blocks(blocks, provider=None) == []
    assert extract_rows_from_text_blocks([], provider=_FakeTextProvider()) == []


def test_extract_rows_from_text_blocks_handles_errors() -> None:
    blocks = [{"block_family": "text", "block_type": "paragraph", "raw_content": "Товар 1"}]

    class _BrokenProvider:
        provider_name = "broken"

        def generate_structured(self, *, prompt: str, schema_name: str, payload: dict[str, Any]) -> dict[str, Any]:
            raise RuntimeError("503 Service Unavailable")

    class _MalformedProvider:
        provider_name = "malformed"

        def generate_structured(self, *, prompt: str, schema_name: str, payload: dict[str, Any]) -> dict[str, Any]:
            return {"items": "bad"}

    assert extract_rows_from_text_blocks(blocks, provider=_BrokenProvider()) == []
    assert extract_rows_from_text_blocks(blocks, provider=_MalformedProvider()) == []

    class _ExhaustedProvider:
        provider_name = "exhausted"

        def generate_structured(self, *, prompt: str, schema_name: str, payload: dict[str, Any]) -> dict[str, Any]:
            del prompt, schema_name, payload
            raise ProviderCycleExhausted("Все модели завершились ошибкой в текущем цикле")

    with pytest.raises(ProviderCycleExhausted):
        extract_rows_from_text_blocks(blocks, provider=_ExhaustedProvider())


def test_attributes_from_facts_keeps_arbitrary_fields() -> None:
    facts = {
        "title": "Светильник",
        "description": "Описание",
        "price": "100",
        "currency": "USD",
        "sku": "SKU-1",
        "brand": "QIXIN",
        "Мощность": "36W",
        "IP": "IP65",
        "empty": "   ",
        "_sheet_role": "unknown",
        "sheet_role_hint": "catalog",
    }
    attrs = attributes_from_facts(facts)
    assert attrs == {"brand": "QIXIN", "Мощность": "36W", "IP": "IP65"}


def test_continue_after_parse_extracts_products_from_plain_text(monkeypatch: pytest.MonkeyPatch) -> None:
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        poolclass=StaticPool,
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(engine, expire_on_commit=False)

    class _FakeOpenRouter:
        provider_name = "openrouter"

        def __init__(self, **_kwargs: object) -> None:
            pass

        def generate_structured(self, *, prompt: str, schema_name: str, payload: dict[str, Any]) -> dict[str, Any]:
            del prompt
            if schema_name == "ExtractedTextProducts":
                return {
                    "items": [
                        {
                            "title": "Светильник промышленный",
                            "source_product_code": "LED-36",
                            "price": "45",
                            "currency": "USD",
                            "attributes": {"Мощность": "36W", "Степень защиты": "IP65"},
                        }
                    ]
                }
            if schema_name == "GeneratedCardFields":
                return {
                    "title": "Светильник промышленный",
                    "description": "Надёжный светильник 36W IP65",
                    "short_description": "Светильник LED-36",
                    "bullets": [],
                    "used_facts": ["title"],
                }
            if schema_name == "GeneratedCategory":
                return {"path": "Освещение / Промышленные светильники", "alternatives": []}
            if schema_name == "TranslationResult":
                return {"text": f"[{payload['target_language']}] {payload['text']}"}
            raise AssertionError(f"Unexpected schema: {schema_name}")

    def _fake_provider(_settings: object, *, tier: str = "standard", **_kwargs: object) -> _FakeOpenRouter:
        del tier
        return _FakeOpenRouter()

    # Изолируем и text-extract, и card-gen от Redis/реального OpenRouter.
    monkeypatch.setattr("app.services.job_pipeline.cards.OpenRouterChatProvider", _FakeOpenRouter)
    monkeypatch.setattr("app.services.job_pipeline.cards.build_text_provider", _fake_provider)
    monkeypatch.setattr("app.services.job_pipeline.runner.build_text_provider", _fake_provider)

    with factory() as session:
        job = ProcessingJob(
            workflow_status=WorkflowStatus.PROCESSING.value,
            max_ai_budget=Decimal("5"),
            ai_budget_currency="USD",
        )
        session.add(job)
        session.flush()
        document = SourceDocument(
            processing_job_id=job.id,
            original_filename="offer.txt",
            content_sha256="e" * 64,
            storage_key="quarantine/offer.txt",
            size_bytes=120,
            scan_status="CLEAN",
            source_metadata_raw={},
        )
        session.add(document)
        session.flush()
        session.add(
            DocumentBlock(
                source_document_id=document.id,
                block_family="text",
                block_type="document",
                source_locator="offer.txt:line=1",
                reading_order=0,
                raw_content="Предлагаем Светильник промышленный (арт. LED-36), 36W, IP65, цена 45 USD.",
                metadata_json={},
            )
        )
        session.commit()

        settings = Settings(
            _env_file=None,  # type: ignore[call-arg]
            openrouter_api_key="test-key",
            openrouter_text_model="nvidia/nemotron-3-nano-omni-30b-a3b-reasoning:free",
            pipeline_max_cards=10,
        )
        result = continue_after_parse(session, settings, job_id=job.id, document_id=document.id)
        session.refresh(job)

        assert result.cards == 1
        assert job.workflow_status == WorkflowStatus.READY_FOR_REVIEW.value
        card = session.execute(select(ProductCard).where(ProductCard.processing_job_id == job.id)).scalar_one()
        assert card.payload["facts"]["title"] == "Светильник промышленный"
        assert card.payload["fields"]["attributes"] == {"Мощность": "36W", "Степень защиты": "IP65"}

    engine.dispose()
