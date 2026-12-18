"""Unit-тесты для LLM-маппинга неизвестных заголовков таблиц (`header_mapper`)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.agents.catalog_extraction import CatalogExtractionAgent
from app.agents.header_mapper import extract_table_preview, infer_header_mapping
from app.config import Settings
from app.models import Base, DocumentBlock, ProcessingJob, ProductCard, SourceDocument
from app.schemas.enums import WorkflowStatus
from app.services.job_pipeline import continue_after_parse


def _make_table_blocks(rows: list[list[str]]) -> list[dict[str, Any]]:
    blocks: list[dict[str, Any]] = []
    for row_idx, row in enumerate(rows):
        is_header = row_idx == 0
        for col_idx, value in enumerate(row):
            blocks.append(
                {
                    "block_family": "table",
                    "block_type": "header_cell" if is_header else "cell",
                    "source_locator": f"price.csv:row={row_idx}:col={col_idx}",
                    "raw_content": value,
                    "metadata": {
                        "row": row_idx,
                        "col": col_idx,
                        "is_header_row": "true" if is_header else "false",
                    },
                }
            )
    return blocks


def test_extract_table_preview_limits_sample_rows_and_skips_noise() -> None:
    blocks = _make_table_blocks(
        [
            ["Item Desc", "Арт. пост.", "Оптовая цена", ""],
            ["Кресло Эрго", "ART-1", "1500", "ignored"],
            ["Стол Офис", "ART-2", "2500", "ignored"],
            ["Шкаф Лофт", "ART-3", "3500", "ignored"],
            ["Тумба Мини", "ART-4", "900", "ignored"],
        ]
    )
    blocks.append({"block_family": "table", "block_type": "empty_row", "raw_content": ""})
    blocks.append({"block_family": "text", "block_type": "paragraph", "raw_content": "Просто текст"})

    headers, sample_rows = extract_table_preview(blocks, max_sample_rows=3)

    assert headers == ["Item Desc", "Арт. пост.", "Оптовая цена"]
    assert len(sample_rows) == 3
    assert sample_rows[0] == {"Item Desc": "Кресло Эрго", "Арт. пост.": "ART-1", "Оптовая цена": "1500"}
    assert extract_table_preview([]) == ([], [])


def test_infer_header_mapping_skips_llm_when_all_headers_known() -> None:
    agent = CatalogExtractionAgent()
    called = False

    class _FailIfCalledProvider:
        provider_name = "fail-if-called"

        def generate_structured(self, *, prompt: str, schema_name: str, payload: dict[str, Any]) -> dict[str, Any]:
            nonlocal called
            called = True
            raise AssertionError("LLM не должен вызываться, когда все заголовки известны")

    blocks = _make_table_blocks([["Title", "SKU", "Price"], ["Стул", "S1", "100"]])
    mapping = infer_header_mapping(blocks, provider=_FailIfCalledProvider(), known_lookup=agent.known_headers)

    assert mapping == {}
    assert called is False
    assert infer_header_mapping(blocks, provider=None, known_lookup=agent.known_headers) == {}


def test_infer_header_mapping_validates_and_applies_to_extraction() -> None:
    agent = CatalogExtractionAgent()
    captured: list[dict[str, Any]] = []

    class _FakeMapperProvider:
        provider_name = "fake"

        def generate_structured(self, *, prompt: str, schema_name: str, payload: dict[str, Any]) -> dict[str, Any]:
            assert schema_name == "TableHeaderMapping"
            assert '{"mapping":' in prompt
            captured.append(payload)
            return {
                "mapping": {
                    "Item Desc": "title",
                    "Арт. пост.": "source_product_code",
                    "Оптовая цена": "price",
                    "Dimensions": None,
                    "UnknownCol": "invalid_field",
                    "Brand": "brand",  # уже известный заголовок (не в unmapped) — должен игнорироваться
                }
            }

    blocks = _make_table_blocks(
        [
            ["Brand", "Item Desc", "Арт. пост.", "Оптовая цена", "Dimensions"],
            ["Ergo", "Кресло поворотное", "SUP-99", "450", "60x60x120"],
        ]
    )
    mapping = infer_header_mapping(blocks, provider=_FakeMapperProvider(), known_lookup=agent.known_headers)

    # Dimensions уже в синонимах → в LLM уходят только неизвестные заголовки
    assert captured[0]["unmapped_headers"] == ["Item Desc", "Арт. пост.", "Оптовая цена"]
    assert mapping == {
        "item desc": "title",
        "арт. пост.": "source_product_code",
        "оптовая цена": "price",
    }

    extraction, _ = agent.extract_rows(blocks, header_mapping=mapping)
    assert extraction.rows == [
        {
            "brand": "Ergo",
            "title": "Кресло поворотное",
            "source_product_code": "SUP-99",
            "price": "450",
            "dimensions": "60x60x120",
        }
    ]
    result = agent.run(uuid4(), blocks, header_mapping=mapping)
    fields = {ev.target_field: ev.normalized_candidate for ev in result.evidence}
    assert fields == {
        "brand": "Ergo",
        "title": "Кресло поворотное",
        "source_product_code": "SUP-99",
        "price": "450",
        "dimensions": "60x60x120",
    }


def test_infer_header_mapping_handles_errors_and_bad_payload() -> None:
    agent = CatalogExtractionAgent()
    blocks = _make_table_blocks([["Item Desc"], ["Товар 1"]])

    class _BrokenProvider:
        provider_name = "broken"

        def generate_structured(self, *, prompt: str, schema_name: str, payload: dict[str, Any]) -> dict[str, Any]:
            raise RuntimeError("429 Too Many Requests")

    class _MalformedProvider:
        provider_name = "malformed"

        def generate_structured(self, *, prompt: str, schema_name: str, payload: dict[str, Any]) -> dict[str, Any]:
            return {"mapping": "not-a-dict"}

    assert infer_header_mapping(blocks, provider=_BrokenProvider(), known_lookup=agent.known_headers) == {}
    assert infer_header_mapping(blocks, provider=_MalformedProvider(), known_lookup=agent.known_headers) == {}


def test_continue_after_parse_uses_llm_header_mapping(monkeypatch: pytest.MonkeyPatch) -> None:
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
            if schema_name == "TableHeaderMapping":
                return {
                    "mapping": {
                        "Item Desc": "title",
                        "Арт. пост.": "source_product_code",
                        "Оптовая цена": "price",
                    }
                }
            if schema_name == "GeneratedCardFields":
                return {
                    "title": "Офисное кресло Ergo",
                    "description": "Удобное офисное кресло",
                    "short_description": "Кресло Ergo",
                    "bullets": [],
                    "used_facts": ["title"],
                }
            if schema_name == "TranslationResult":
                return {"text": f"[{payload['target_language']}] {payload['text']}"}
            raise AssertionError(f"Unexpected schema: {schema_name}")

    monkeypatch.setattr("app.services.job_pipeline.cards.OpenRouterChatProvider", _FakeOpenRouter)

    class _FakeTextProvider:
        provider_name = "fake-text"

        def generate_structured(self, *, prompt: str, schema_name: str, payload: dict[str, Any]) -> dict[str, Any]:
            return _FakeOpenRouter().generate_structured(prompt=prompt, schema_name=schema_name, payload=payload)

    fake_provider = _FakeTextProvider()
    monkeypatch.setattr(
        "app.services.job_pipeline.runner.build_text_provider",
        lambda *args, **kwargs: fake_provider,
    )
    monkeypatch.setattr(
        "app.services.job_pipeline.cards.build_text_provider",
        lambda *args, **kwargs: fake_provider,
    )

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
            original_filename="custom_headers.csv",
            content_sha256="d" * 64,
            storage_key="quarantine/custom_headers.csv",
            size_bytes=64,
            scan_status="CLEAN",
            source_metadata_raw={},
        )
        session.add(document)
        session.flush()
        raw_rows = [
            ("header_cell", "Item Desc", 0, 0, True),
            ("header_cell", "Арт. пост.", 0, 1, True),
            ("header_cell", "Оптовая цена", 0, 2, True),
            ("header_cell", "Currency", 0, 3, True),
            ("cell", "Офисное кресло Ergo", 1, 0, False),
            ("cell", "VNT-100", 1, 1, False),
            ("cell", "320", 1, 2, False),
            ("cell", "USD", 1, 3, False),
        ]
        for idx, (btype, val, row_no, col_no, is_hdr) in enumerate(raw_rows):
            session.add(
                DocumentBlock(
                    source_document_id=document.id,
                    block_family="table",
                    block_type=btype,
                    source_locator=f"custom_headers.csv:row={row_no}:col={col_no}",
                    reading_order=idx,
                    raw_content=val,
                    metadata_json={
                        "row": row_no,
                        "col": col_no,
                        "is_header_row": "true" if is_hdr else "false",
                    },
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
        assert card.payload["facts"]["title"] == "Офисное кресло Ergo"
        assert card.payload["facts"]["sku"] == "VNT-100"
        assert Decimal(card.payload["price"]["amount"]) == Decimal("320")
        assert card.payload["price"]["currency"] == "USD"

    engine.dispose()


def test_extract_rows_fallback_identity_for_manifest_columns() -> None:
    """Манифест без SKU/title (`Sample ID`, `Catalog ID`, `Observed scenario`) даёт отдельные строки."""
    agent = CatalogExtractionAgent()
    blocks = _make_table_blocks(
        [
            ["Sample ID", "Catalog ID", "Observed scenario"],
            ["SLM-001", "QX-HW-03", "electrical outlets and switches"],
            ["SLM-002", "QX-HW-03", "ventilation fans"],
            ["SLM-003", "QX-BATH-01", "bathroom vanity sets"],
        ]
    )

    extraction, issues = agent.extract_rows(blocks)

    assert issues == []
    assert len(extraction.rows) == 3
    assert [row["source_product_code"] for row in extraction.rows] == ["SLM-001", "SLM-002", "SLM-003"]
    assert [row["title"] for row in extraction.rows] == [
        "electrical outlets and switches",
        "ventilation fans",
        "bathroom vanity sets",
    ]
    # Групповая колонка остаётся атрибутом, а не моделью/SKU.
    assert all("model_code" not in row for row in extraction.rows)
    assert extraction.rows[0]["Catalog ID"] == "QX-HW-03"


def test_extract_rows_fallback_identity_does_not_override_canonical_headers() -> None:
    """При наличии канонического заголовка fallback не включается."""
    agent = CatalogExtractionAgent()
    blocks = _make_table_blocks(
        [
            ["SKU", "Catalog ID", "Sample ID"],
            ["A-1", "QX", "S-1"],
            ["A-2", "QX", "S-2"],
        ]
    )

    extraction, _ = agent.extract_rows(blocks)

    assert len(extraction.rows) == 2
    assert [row["source_product_code"] for row in extraction.rows] == ["A-1", "A-2"]
    assert all("Sample ID" in row and "Catalog ID" in row for row in extraction.rows)
    assert all("model_code" not in row for row in extraction.rows)


def test_extract_rows_headerless_csv_splits_rows() -> None:
    """CSV без строки заголовков: строки данных дают отдельные товары, а не одну склейку."""
    agent = CatalogExtractionAgent()
    blocks = _make_table_blocks(
        [
            ["A-1", "Chair", "100"],
            ["A-2", "Desk", "200"],
        ]
    )
    # CSV-парсер считает шапкой row=0; уберём флаг, как это делает `_detect_header_row_index`.
    for block in blocks:
        block["block_type"] = "cell"
        block["metadata"]["is_header_row"] = "false"

    extraction, _ = agent.extract_rows(blocks)

    assert len(extraction.rows) == 2
    assert [row["source_product_code"] for row in extraction.rows] == ["A-1", "A-2"]
    assert [row["title"] for row in extraction.rows] == ["Chair", "Desk"]
