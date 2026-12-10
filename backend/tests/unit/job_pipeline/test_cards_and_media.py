"""Тесты генерации карточек, локализации и прикрепления медиа."""

from __future__ import annotations

from collections.abc import Callable
from types import SimpleNamespace
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.cards.mappers import media_for_card
from app.config import Settings
from app.models import (
    DocumentBlock,
    ProcessingJob,
    Product,
    ProductCard,
    ProductCardLocale,
    ProductMedia,
    SourceDocument,
    UserClarification,
)
from app.schemas.enums import ProductEntityRole, WorkflowStatus
from app.services.job_pipeline import _facts_for_product, continue_after_parse
from app.services.job_pipeline.cards import generate_cards_for_job
from app.services.job_pipeline.persistence import attach_source_image_media


def test_facts_for_product_copies_variant_description() -> None:
    """Атрибуты варианта (в т.ч. description) попадают в confirmed facts карточки."""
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


def test_generate_cards_for_job_translates_locales_with_openrouter(
    session: Session,
    make_job_and_doc: Callable[..., tuple[ProcessingJob, SourceDocument]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """При настроенном OpenRouter генерация карточек использует LLM и для генерации, и для перевода локалей."""
    job, document = make_job_and_doc("catalog.pdf", sha_char="e", size_bytes=128)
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
            if schema_name == "GeneratedCategory":
                return {"path": "Электрика / Автоматические выключатели", "alternatives": []}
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


def test_pipeline_attaches_uploaded_image_as_primary_card_media(
    session: Session,
    make_job_and_doc: Callable[..., tuple[ProcessingJob, SourceDocument]],
) -> None:
    """Загруженное фото привязывается как ProductMedia и подставляется в primary медиа карточки."""
    job, document = make_job_and_doc("modern_chair.jpg", sha_char="1", mime_type="image/jpeg", size_bytes=2048)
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


def test_attach_source_image_media_is_idempotent(
    session: Session,
    make_job_and_doc: Callable[..., tuple[ProcessingJob, SourceDocument]],
) -> None:
    """Повторный вызов attach_source_image_media не создаёт дубликаты ProductMedia."""
    job, document = make_job_and_doc("lamp.png", sha_char="2", mime_type="image/png", size_bytes=512)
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


def test_attach_source_image_media_creates_clarification_when_multiple_products(
    session: Session,
    make_job_and_doc: Callable[..., tuple[ProcessingJob, SourceDocument]],
) -> None:
    """При нескольких товарах фото не привязывается ко всем — создаётся несвязанный ProductMedia и уточнение."""
    job, document = make_job_and_doc("room_photo.jpg", sha_char="3", mime_type="image/jpeg", size_bytes=1024)
    p1 = Product(
        processing_job_id=job.id,
        entity_role=ProductEntityRole.STANDALONE_SELLABLE.value,
        title_raw="Oak Chair",
        attributes={},
        source_metadata_raw={},
    )
    p2 = Product(
        processing_job_id=job.id,
        entity_role=ProductEntityRole.STANDALONE_SELLABLE.value,
        title_raw="Oak Table",
        attributes={},
        source_metadata_raw={},
    )
    session.add_all([p1, p2])
    session.commit()

    blocks: list[dict[str, Any]] = [
        {"block_type": "image", "metadata": {"width": "1024", "height": "768"}},
    ]
    assert attach_source_image_media(session, job_id=job.id, document=document, blocks=blocks) == 0
    assert attach_source_image_media(session, job_id=job.id, document=document, blocks=blocks) == 0

    media_rows = list(session.execute(select(ProductMedia).where(ProductMedia.processing_job_id == job.id)).scalars())
    assert len(media_rows) == 1
    assert media_rows[0].product_id is None
    assert media_rows[0].source_document_id == document.id
    assert media_rows[0].storage_key == document.storage_key

    clarifications = list(
        session.execute(select(UserClarification).where(UserClarification.processing_job_id == job.id)).scalars()
    )
    assert len(clarifications) == 1
    clar = clarifications[0]
    assert clar.question_id == f"media-assign:{document.id}"
    assert clar.target_field == "media"
    assert clar.is_blocking is False
    assert clar.answer_options == [
        {"product_id": str(p1.id), "label": "Oak Chair"},
        {"product_id": str(p2.id), "label": "Oak Table"},
    ]


def test_attach_source_image_media_attaches_to_all_target_products_from_same_photo(
    session: Session,
    make_job_and_doc: Callable[..., tuple[ProcessingJob, SourceDocument]],
) -> None:
    """Если на одном фото распознано несколько товаров, фото привязывается к ним без уточнения и без чужих товаров."""
    job, document = make_job_and_doc("set_photo.jpg", sha_char="4", mime_type="image/jpeg", size_bytes=2048)
    p1 = Product(
        processing_job_id=job.id,
        entity_role=ProductEntityRole.STANDALONE_SELLABLE.value,
        title_raw="Sofa",
        attributes={},
        source_metadata_raw={},
    )
    p2 = Product(
        processing_job_id=job.id,
        entity_role=ProductEntityRole.STANDALONE_SELLABLE.value,
        title_raw="Armchair",
        attributes={},
        source_metadata_raw={},
    )
    p_other = Product(
        processing_job_id=job.id,
        entity_role=ProductEntityRole.STANDALONE_SELLABLE.value,
        title_raw="Other Catalog Item",
        attributes={},
        source_metadata_raw={},
    )
    session.add_all([p1, p2, p_other])
    session.commit()

    blocks: list[dict[str, Any]] = [
        {"block_type": "image", "metadata": {"width": "1280", "height": "960"}},
    ]
    assert (
        attach_source_image_media(
            session,
            job_id=job.id,
            document=document,
            blocks=blocks,
            target_product_ids=[p1.id, p2.id],
        )
        == 2
    )
    assert (
        attach_source_image_media(
            session,
            job_id=job.id,
            document=document,
            blocks=blocks,
            target_product_ids=[p1.id, p2.id],
        )
        == 0
    )

    media_rows = list(session.execute(select(ProductMedia).where(ProductMedia.processing_job_id == job.id)).scalars())
    assert {row.product_id for row in media_rows} == {p1.id, p2.id}
    assert session.execute(select(UserClarification).where(UserClarification.processing_job_id == job.id)).all() == []
