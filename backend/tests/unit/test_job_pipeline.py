"""Пайплайн после parse: extract → structure → cards до READY_FOR_REVIEW."""

from __future__ import annotations

from collections.abc import Iterator
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.config import Settings
from app.models import (
    Base,
    DocumentBlock,
    MarketplacePublication,
    ProcessingJob,
    ProcessingStageRun,
    Product,
    ProductCard,
    ProductMedia,
    ProductVariant,
    SourceDocument,
)
from app.schemas.enums import ApprovalStatus, ProductEntityRole, StageRunStatus, WorkflowStatus
from app.services.job_pipeline import continue_after_parse
from app.services.job_progress import build_job_progress


@pytest.fixture
def session() -> Iterator[Session]:
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        poolclass=StaticPool,
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(engine, expire_on_commit=False)
    with factory() as db:
        yield db
    engine.dispose()


def test_pipeline_builds_pending_cards_for_review(session: Session) -> None:
    """После parse появляются карточки PENDING и статус READY_FOR_REVIEW, без publish."""
    job = ProcessingJob(
        workflow_status=WorkflowStatus.PROCESSING.value,
        max_ai_budget=Decimal("5"),
        ai_budget_currency="USD",
    )
    session.add(job)
    session.flush()
    document = SourceDocument(
        processing_job_id=job.id,
        original_filename="catalog.csv",
        content_sha256="a" * 64,
        storage_key="quarantine/x.csv",
        size_bytes=12,
        scan_status="CLEAN",
        source_metadata_raw={},
    )
    session.add(document)
    session.flush()
    cells = [
        ("header_cell", "Артикул", 0, 0, True),
        ("header_cell", "Наименование", 0, 1, True),
        ("header_cell", "Цена", 0, 2, True),
        ("header_cell", "Валюта", 0, 3, True),
        ("cell", "S1", 1, 0, False),
        ("cell", "Стул", 1, 1, False),
        ("cell", "10", 1, 2, False),
        ("cell", "USD", 1, 3, False),
    ]
    for index, (btype, value, row, col, is_header) in enumerate(cells):
        session.add(
            DocumentBlock(
                source_document_id=document.id,
                block_family="table",
                block_type=btype,
                source_locator=f"catalog.csv:row={row}:col={col}",
                reading_order=index,
                raw_content=value,
                metadata_json={
                    "row": row,
                    "col": col,
                    "is_header_row": "true" if is_header else "false",
                },
            )
        )
    session.commit()

    settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        pipeline_max_cards=10,
    )
    result = continue_after_parse(session, settings, job_id=job.id, document_id=document.id)
    session.commit()

    assert result.cards >= 1
    assert session.execute(select(Product)).scalars().first() is not None
    card = session.execute(select(ProductCard).where(ProductCard.is_latest.is_(True))).scalars().first()
    assert card is not None
    assert card.approval_status == ApprovalStatus.PENDING.value
    assert session.execute(select(MarketplacePublication)).scalars().first() is None
    session.refresh(job)
    assert job.workflow_status == WorkflowStatus.READY_FOR_REVIEW.value


def test_pipeline_empty_pdf_pages_create_pending_cards(session: Session) -> None:
    """Сканный PDF без текста всё равно даёт карточки на review."""
    job = ProcessingJob(
        workflow_status=WorkflowStatus.PROCESSING.value,
        max_ai_budget=Decimal("5"),
        ai_budget_currency="USD",
    )
    session.add(job)
    session.flush()
    document = SourceDocument(
        processing_job_id=job.id,
        original_filename="scan.pdf",
        content_sha256="b" * 64,
        storage_key="quarantine/scan.pdf",
        size_bytes=100,
        scan_status="CLEAN",
        source_metadata_raw={},
    )
    session.add(document)
    session.flush()
    for page in (1, 2):
        session.add(
            DocumentBlock(
                source_document_id=document.id,
                block_family="page",
                block_type="pdf_page",
                source_locator=f"scan.pdf:page={page}",
                reading_order=page,
                raw_content="",
                metadata_json={"page_number": page},
            )
        )
    session.commit()

    settings = Settings(_env_file=None, pipeline_max_cards=10)  # type: ignore[call-arg]
    result = continue_after_parse(session, settings, job_id=job.id, document_id=document.id)
    session.commit()

    assert result.cards == 2
    cards = session.execute(select(ProductCard).where(ProductCard.is_latest.is_(True))).scalars().all()
    assert len(cards) == 2
    assert all(card.approval_status == ApprovalStatus.PENDING.value for card in cards)
    titles = [str((card.payload or {}).get("fields", {}).get("title") or card.payload) for card in cards]
    assert any("scan" in title.lower() or "page" in title.lower() for title in titles)
    for card in cards:
        facts = (card.payload or {}).get("facts") or {}
        fields = (card.payload or {}).get("fields") or {}
        assert facts.get("description"), "description из страницы должен попасть в facts"
        assert fields.get("description") != fields.get("title")
        assert str(facts["description"]).startswith("Source page")
    session.refresh(job)
    assert job.workflow_status == WorkflowStatus.READY_FOR_REVIEW.value


def test_facts_for_product_copies_variant_description() -> None:
    """Атрибуты варианта (в т.ч. description) попадают в confirmed facts карточки."""
    from types import SimpleNamespace

    from app.services.job_pipeline import _facts_for_product

    product = SimpleNamespace(
        title_raw="QIXIN Series — page 31",
        title_normalized=None,
        brand_name="QIXIN",
        source_product_code=None,
        gtin=None,
        source_price_amount=None,
        source_price_currency=None,
        manufacturer_model_code=None,
        attributes={},
    )
    variant = SimpleNamespace(
        title_raw="QIXIN Series — page 31",
        source_product_code="P0031",
        gtin=None,
        source_price_amount=None,
        source_price_currency=None,
        attributes={
            "description": "Source page 31 from catalog.pdf — scanned page without text layer.",
            "category": "Bathroom cabinet Series",
        },
    )
    facts = _facts_for_product(product, variant)  # type: ignore[arg-type]
    assert facts["title"] == "QIXIN Series — page 31"
    assert facts["description"].startswith("Source page 31")
    assert facts["category"] == "Bathroom cabinet Series"
    assert facts["brand"] == "QIXIN"


def test_build_job_progress_reports_smooth_weighted_percent(session: Session) -> None:
    """Прогресс канонического пайплайна растёт плавно от 1% до 100% с шагом по страницам и карточкам."""
    job = ProcessingJob(
        workflow_status=WorkflowStatus.PROCESSING.value,
        max_ai_budget=Decimal("5"),
        ai_budget_currency="USD",
    )
    session.add(job)
    session.flush()
    document = SourceDocument(
        processing_job_id=job.id,
        original_filename="catalog.pdf",
        content_sha256="d" * 64,
        storage_key="quarantine/catalog.pdf",
        size_bytes=128,
        scan_status="CLEAN",
        source_metadata_raw={},
    )
    session.add(document)
    session.flush()

    parse_run = ProcessingStageRun(
        processing_job_id=job.id,
        source_document_id=document.id,
        stage_name="source_parse",
        status=StageRunStatus.RUNNING.value,
        checkpoint={},
    )
    session.add(parse_run)
    session.flush()
    assert build_job_progress(session, job).percent == 1

    parse_run.status = StageRunStatus.SUCCEEDED.value
    session.flush()
    assert build_job_progress(session, job).percent == 10

    extract_run = ProcessingStageRun(
        processing_job_id=job.id,
        source_document_id=document.id,
        stage_name="catalog_extract",
        status=StageRunStatus.RUNNING.value,
        checkpoint={"items_done": 0, "items_total": 10},
    )
    session.add(extract_run)
    session.flush()

    extract_percents: list[int] = []
    for done in range(1, 11):
        extract_run.checkpoint = {"items_done": done, "items_total": 10}
        session.flush()
        extract_percents.append(build_job_progress(session, job).percent)
    assert extract_percents == [14, 19, 24, 28, 32, 37, 42, 46, 50, 55]

    extract_run.status = StageRunStatus.SUCCEEDED.value
    struct_run = ProcessingStageRun(
        processing_job_id=job.id,
        source_document_id=document.id,
        stage_name="product_structuring",
        status=StageRunStatus.SUCCEEDED.value,
        checkpoint={},
    )
    session.add(struct_run)
    session.flush()
    assert build_job_progress(session, job).percent == 65

    card_run = ProcessingStageRun(
        processing_job_id=job.id,
        source_document_id=document.id,
        stage_name="card_content",
        status=StageRunStatus.RUNNING.value,
        checkpoint={"items_done": 0, "items_total": 5},
    )
    session.add(card_run)
    session.flush()
    card_percents: list[int] = []
    for done in range(1, 6):
        card_run.checkpoint = {"items_done": done, "items_total": 5}
        session.flush()
        card_percents.append(build_job_progress(session, job).percent)
    assert card_percents == [72, 79, 86, 93, 100]

    card_run.status = StageRunStatus.SUCCEEDED.value
    session.flush()
    assert build_job_progress(session, job).percent == 100


def test_vlm_pipeline_updates_running_checkpoint_per_page(
    session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Во время VLM этап `catalog_extract` остаётся RUNNING и обновляет прогресс на каждой странице."""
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
        content_sha256="e" * 64,
        storage_key="quarantine/sofa.pdf",
        size_bytes=256,
        scan_status="CLEAN",
        source_metadata_raw={},
    )
    session.add(document)
    session.flush()
    session.add(
        ProcessingStageRun(
            processing_job_id=job.id,
            source_document_id=document.id,
            stage_name="source_parse",
            status=StageRunStatus.SUCCEEDED.value,
            checkpoint={},
        )
    )
    for page in (1, 2, 3):
        session.add(
            DocumentBlock(
                source_document_id=document.id,
                block_family="page",
                block_type="pdf_page",
                source_locator=f"sofa.pdf:page={page}",
                reading_order=page,
                raw_content="",
                metadata_json={"page_number": page},
            )
        )
    session.commit()

    monkeypatch.setattr(
        "app.services.job_pipeline.vlm_extract.iter_pdf_pages_jpeg",
        lambda *_a, **_kw: iter([(1, b"\xff\xd8\xff\xe0"), (2, b"\xff\xd8\xff\xe0"), (3, b"\xff\xd8\xff\xe0")]),
    )

    observed_during_vlm: list[tuple[str, int, int, int]] = []

    class _FakeVLM:
        provider_name = "openrouter"

        def __init__(self, **_kwargs: object) -> None:
            pass

        def extract_products_from_image(
            self,
            *_args: object,
            page_number: int | None = None,
            **_kwargs: object,
        ) -> list[dict[str, object]]:
            run = session.execute(
                select(ProcessingStageRun).where(
                    ProcessingStageRun.processing_job_id == job.id,
                    ProcessingStageRun.stage_name == "catalog_extract",
                )
            ).scalar_one()
            cp = run.checkpoint or {}
            observed_during_vlm.append(
                (
                    run.status,
                    int(cp.get("items_done", -1)),
                    int(cp.get("items_total", -1)),
                    build_job_progress(session, job).percent,
                )
            )
            return [{"title": f"Sofa {page_number}", "brand": "QIXIN", "category": "Sofas"}]

    monkeypatch.setattr("app.services.job_pipeline.vlm_extract.OpenRouterVisionProvider", _FakeVLM)

    settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        openrouter_api_key="test-key",
        openrouter_text_model="",
        pipeline_max_cards=10,
    )
    result = continue_after_parse(
        session,
        settings,
        job_id=job.id,
        document_id=document.id,
        content=b"%PDF-1.4",
        commit_progress=True,
    )
    assert result.cards == 3
    assert observed_during_vlm == [
        (StageRunStatus.RUNNING.value, 0, 3, 10),
        (StageRunStatus.RUNNING.value, 1, 3, 25),
        (StageRunStatus.RUNNING.value, 2, 3, 40),
    ]
    final_progress = build_job_progress(session, job)
    assert final_progress.percent == 100
    assert final_progress.stages_succeeded == 4


def test_generate_cards_for_job_translates_locales_with_openrouter(
    session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    """При настроенном OpenRouter генерация карточек использует LLM и для генерации, и для перевода локалей."""
    from app.models import ProductCardLocale
    from app.services.job_pipeline.cards import generate_cards_for_job

    job = ProcessingJob(
        workflow_status=WorkflowStatus.PROCESSING.value,
        max_ai_budget=Decimal("5"),
        ai_budget_currency="USD",
    )
    session.add(job)
    session.flush()
    document = SourceDocument(
        processing_job_id=job.id,
        original_filename="catalog.pdf",
        content_sha256="e" * 64,
        storage_key="quarantine/catalog.pdf",
        size_bytes=128,
        scan_status="CLEAN",
        source_metadata_raw={},
    )
    session.add(document)
    session.flush()
    session.add(
        Product(
            processing_job_id=job.id,
            entity_role=ProductEntityRole.STANDALONE_SELLABLE.value,
            title_raw="Leakage Circuit Breaker",
            brand_name="CHINT",
            attributes={"description": "White breaker with purple switch"},
        )
    )
    session.commit()

    class _FakeTextProvider:
        provider_name = "openrouter"

        def __init__(self, **_kwargs: object) -> None:
            pass

        def generate_structured(self, *, prompt: str, schema_name: str, payload: dict[str, Any]) -> dict[str, Any]:
            del prompt
            if schema_name == "GeneratedCardFields":
                return {
                    "title": "CHINT Выключатель дифференциального тока",
                    "description": "Белый выключатель CHINT с фиолетовым переключателем",
                    "short_description": "CHINT УЗО",
                    "bullets": [],
                    "used_facts": ["title", "description", "brand"],
                }
            if schema_name == "TranslationResult":
                target = payload["target_language"]
                return {"text": f"[{target}] {payload['text']}"}
            raise AssertionError(f"Unexpected schema: {schema_name}")

    monkeypatch.setattr("app.services.job_pipeline.cards.OpenRouterChatProvider", _FakeTextProvider)

    settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        openrouter_api_key="test-key",
        openrouter_text_model="openai/gpt-4o-mini",
        pipeline_max_cards=10,
    )
    count = generate_cards_for_job(
        session,
        settings,
        job=job,
        document_id=document.id,
        input_fp="fp",
        max_cards=10,
        commit_progress=True,
    )
    assert count == 1
    locales = {row.locale: row for row in session.execute(select(ProductCardLocale)).scalars()}
    assert locales["ru"].title == "CHINT Выключатель дифференциального тока"
    assert locales["ru"].description == "Белый выключатель CHINT с фиолетовым переключателем"
    assert locales["ru"].original_title == "Leakage Circuit Breaker"
    assert locales["en"].title == "Leakage Circuit Breaker"
    assert locales["zh-CN"].title == "[zh-CN] Leakage Circuit Breaker"


def test_pipeline_finishes_terminal_when_no_cards_created(session: Session) -> None:
    """Если карточки не созданы, задача завершается (COMPLETED, is_terminal=True) и не висит в PROCESSING."""
    job = ProcessingJob(
        workflow_status=WorkflowStatus.PROCESSING.value,
        max_ai_budget=Decimal("5"),
        ai_budget_currency="USD",
    )
    session.add(job)
    session.flush()
    document = SourceDocument(
        processing_job_id=job.id,
        original_filename="empty.csv",
        content_sha256="b" * 64,
        storage_key="quarantine/empty.csv",
        size_bytes=8,
        scan_status="CLEAN",
        source_metadata_raw={},
    )
    session.add(document)
    session.commit()

    settings = Settings(_env_file=None, pipeline_max_cards=10)  # type: ignore[call-arg]
    result = continue_after_parse(session, settings, job_id=job.id, document_id=document.id)
    session.refresh(job)

    assert result.cards == 0
    assert job.workflow_status == WorkflowStatus.DONE.value
    progress = build_job_progress(session, job)
    assert progress is not None
    assert progress.is_terminal is True


def test_pipeline_builds_cards_from_supplier_sku_and_model_without_title_column(session: Session) -> None:
    """Таблица с Supplier SKU и Model без колонки Title создаёт карточки с fallback-заголовком."""
    job = ProcessingJob(
        workflow_status=WorkflowStatus.PROCESSING.value,
        max_ai_budget=Decimal("5"),
        ai_budget_currency="USD",
    )
    session.add(job)
    session.flush()
    document = SourceDocument(
        processing_job_id=job.id,
        original_filename="supplier_prices.csv",
        content_sha256="c" * 64,
        storage_key="quarantine/supplier_prices.csv",
        size_bytes=64,
        scan_status="CLEAN",
        source_metadata_raw={},
    )
    session.add(document)
    session.flush()
    cells = [
        ("header_cell", "Supplier SKU", 0, 0, True),
        ("header_cell", "Model", 0, 1, True),
        ("header_cell", "Price", 0, 2, True),
        ("header_cell", "Currency", 0, 3, True),
        ("cell", "TEST-VNT-800-OAK", 1, 0, False),
        ("cell", "VNT-800", 1, 1, False),
        ("cell", "329", 1, 2, False),
        ("cell", "USD", 1, 3, False),
    ]
    for index, (btype, value, row, col, is_header) in enumerate(cells):
        session.add(
            DocumentBlock(
                source_document_id=document.id,
                block_family="table",
                block_type=btype,
                source_locator=f"supplier_prices.csv:row={row}:col={col}",
                reading_order=index,
                raw_content=value,
                metadata_json={"row": row, "col": col, "is_header_row": "true" if is_header else "false"},
            )
        )
    session.commit()

    settings = Settings(_env_file=None, pipeline_max_cards=10)  # type: ignore[call-arg]
    result = continue_after_parse(session, settings, job_id=job.id, document_id=document.id)
    session.refresh(job)

    assert result.cards == 1
    assert job.workflow_status == WorkflowStatus.READY_FOR_REVIEW.value
    card = session.execute(select(ProductCard).where(ProductCard.processing_job_id == job.id)).scalar_one()
    assert card.payload["facts"]["title"] == "VNT-800"
    assert card.payload["facts"]["sku"] == "TEST-VNT-800-OAK"


def test_pipeline_deduplicates_duplicate_variant_sku_rows(session: Session) -> None:
    """Дубли строк с одинаковым (product_id, source_product_code) не вызывают UniqueViolation."""
    job = ProcessingJob(
        workflow_status=WorkflowStatus.PROCESSING.value,
        max_ai_budget=Decimal("5"),
        ai_budget_currency="USD",
    )
    session.add(job)
    session.flush()
    document = SourceDocument(
        processing_job_id=job.id,
        original_filename="dup_sku.csv",
        content_sha256="f" * 64,
        storage_key="quarantine/dup_sku.csv",
        size_bytes=64,
        scan_status="CLEAN",
        source_metadata_raw={},
    )
    session.add(document)
    session.flush()
    cells = [
        ("header_cell", "Supplier SKU", 0, 0, True),
        ("header_cell", "Model", 0, 1, True),
        ("header_cell", "Price", 0, 2, True),
        ("header_cell", "Currency", 0, 3, True),
        ("header_cell", "Notes", 0, 4, True),
        ("cell", "TBL-410", 1, 0, False),
        ("cell", "TBL-410", 1, 1, False),
        ("cell", "180", 1, 2, False),
        ("cell", "USD", 1, 3, False),
        ("cell", "First", 1, 4, False),
        ("cell", "TBL-410", 2, 0, False),
        ("cell", "TBL-410", 2, 1, False),
        ("cell", "195", 2, 2, False),
        ("cell", "USD", 2, 3, False),
        ("cell", "Second", 2, 4, False),
    ]
    for index, (btype, value, row, col, is_header) in enumerate(cells):
        session.add(
            DocumentBlock(
                source_document_id=document.id,
                block_family="table",
                block_type=btype,
                source_locator=f"dup_sku.csv:row={row}:col={col}",
                reading_order=index,
                raw_content=value,
                metadata_json={"row": row, "col": col, "is_header_row": "true" if is_header else "false"},
            )
        )
    session.commit()

    settings = Settings(_env_file=None, pipeline_max_cards=10)  # type: ignore[call-arg]
    result = continue_after_parse(session, settings, job_id=job.id, document_id=document.id)
    session.commit()
    session.refresh(job)

    assert result.variants == 1
    assert result.cards == 1
    assert job.workflow_status == WorkflowStatus.READY_FOR_REVIEW.value
    variants = list(session.execute(select(ProductVariant)).scalars())
    assert len(variants) == 1
    assert variants[0].source_product_code == "TBL-410"


def test_pipeline_attaches_uploaded_image_as_primary_card_media(session: Session) -> None:
    """Загруженное фото привязывается как ProductMedia и подставляется в primary медиа карточки."""
    from app.api.v1.cards.mappers import media_for_card

    job = ProcessingJob(
        workflow_status=WorkflowStatus.PROCESSING.value,
        max_ai_budget=Decimal("5"),
        ai_budget_currency="USD",
    )
    session.add(job)
    session.flush()
    document = SourceDocument(
        processing_job_id=job.id,
        original_filename="modern_chair.jpg",
        detected_mime_type="image/jpeg",
        content_sha256="1" * 64,
        storage_key="quarantine/modern_chair.jpg",
        size_bytes=2048,
        scan_status="CLEAN",
        source_metadata_raw={},
    )
    session.add(document)
    session.flush()
    session.add(
        DocumentBlock(
            source_document_id=document.id,
            block_family="media",
            block_type="image",
            source_locator="modern_chair.jpg:image:0",
            reading_order=0,
            raw_content="",
            metadata_json={"mime_type": "image/jpeg", "width": "1200", "height": "900"},
        )
    )
    session.commit()

    settings = Settings(_env_file=None, pipeline_max_cards=10)  # type: ignore[call-arg]
    result = continue_after_parse(session, settings, job_id=job.id, document_id=document.id)
    session.commit()
    session.refresh(job)

    assert result.cards == 1
    assert job.workflow_status == WorkflowStatus.READY_FOR_REVIEW.value

    media_rows = list(session.execute(select(ProductMedia).where(ProductMedia.processing_job_id == job.id)).scalars())
    assert len(media_rows) == 1
    media = media_rows[0]
    assert media.storage_key == document.storage_key
    assert media.source_document_id == document.id
    assert media.mime_type == "image/jpeg"
    assert media.width == 1200
    assert media.height == 900

    card = session.execute(select(ProductCard).where(ProductCard.processing_job_id == job.id)).scalar_one()
    assert card.payload["media"]["primary"] == str(media.id)

    mapped_media = media_for_card(session, card)
    assert len(mapped_media) == 1
    assert mapped_media[0].is_primary is True
    assert mapped_media[0].content_url == f"/api/v1/cards/{card.card_id}/media/{media.id}/content"


def test_attach_source_image_media_is_idempotent(session: Session) -> None:
    """Повторный вызов attach_source_image_media не создаёт дубликаты ProductMedia."""
    from app.services.job_pipeline.persistence import attach_source_image_media

    job = ProcessingJob(
        workflow_status=WorkflowStatus.PROCESSING.value,
        max_ai_budget=Decimal("5"),
        ai_budget_currency="USD",
    )
    session.add(job)
    session.flush()
    document = SourceDocument(
        processing_job_id=job.id,
        original_filename="lamp.png",
        detected_mime_type="image/png",
        content_sha256="2" * 64,
        storage_key="quarantine/lamp.png",
        size_bytes=512,
        scan_status="CLEAN",
        source_metadata_raw={},
    )
    session.add(document)
    product = Product(
        processing_job_id=job.id,
        entity_role=ProductEntityRole.STANDALONE_SELLABLE.value,
        title_raw="Desk Lamp",
        attributes={},
        source_metadata_raw={},
    )
    session.add(product)
    session.commit()

    blocks: list[dict[str, Any]] = [
        {"block_type": "image", "metadata": {"width": "800", "height": "600"}},
    ]
    assert attach_source_image_media(session, job_id=job.id, document=document, blocks=blocks) == 1
    assert attach_source_image_media(session, job_id=job.id, document=document, blocks=blocks) == 0
    media_rows = list(session.execute(select(ProductMedia).where(ProductMedia.product_id == product.id)).scalars())
    assert len(media_rows) == 1
