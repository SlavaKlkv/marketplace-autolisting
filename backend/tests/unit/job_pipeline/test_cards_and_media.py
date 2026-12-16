"""Тесты генерации карточек, локализации и прикрепления медиа."""

from __future__ import annotations

from collections.abc import Callable
from decimal import Decimal
from threading import Barrier
from types import SimpleNamespace
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.cards.mappers import media_for_card
from app.api.v1.cards.routes.media import MoveMediaRequest, move_card_media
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
from app.providers.text_router import ProviderCycleExhausted
from app.schemas.enums import ProductEntityRole, WorkflowStatus
from app.services.clarification import answer_clarification, resolve_clarification
from app.services.job_pipeline import _facts_for_product, continue_after_parse
from app.services.job_pipeline.cards import generate_cards_for_job
from app.services.job_pipeline.embedded_media import attach_embedded_images, iter_embedded_images
from app.services.job_pipeline.matching import match_and_merge_job_products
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


def test_facts_for_product_formats_price_by_currency_minor_units() -> None:
    """Цена из Numeric(18, 6) попадает в факты без хвостовых нулей, по minor units валюты."""
    product = SimpleNamespace(
        title_raw="Стол",
        title_normalized=None,
        brand_name=None,
        source_product_code=None,
        gtin=None,
        source_price_amount=None,
        source_price_currency=None,
        manufacturer_model_code=None,
        attributes={},
    )
    variant = SimpleNamespace(
        title_raw=None,
        source_product_code="SKU-1",
        gtin=None,
        source_price_amount=Decimal("100000.000000"),
        source_price_currency="RUB",
        attributes={},
    )
    facts = _facts_for_product(product, variant)  # type: ignore[arg-type]
    assert facts["price"] == "100000"

    variant.source_price_amount = Decimal("1500.000000")
    variant.source_price_currency = "JPY"
    facts = _facts_for_product(product, variant)  # type: ignore[arg-type]
    assert facts["price"] == "1500"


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
            if schema_name == "BatchTranslationResult":
                target = payload["target_language"]
                return {"items": {k: f"[{target}] {v}" for k, v in payload["items"].items()}}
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
    assert set(locales) == {"ru"}
    assert locales["ru"].title == "CHINT Выключатель дифференциального тока"
    assert locales["ru"].description == "Белый выключатель CHINT с фиолетовым переключателем"
    assert locales["ru"].original_title == "Leakage Circuit Breaker"

    # Ленивый перевод остальных локалей по запросу.
    from app.services.card_versioning import ensure_card_locale
    from app.services.localization import ProviderTextTranslator

    card_row = session.execute(select(ProductCard)).scalar_one()
    translator = ProviderTextTranslator(_FakeTextProvider())
    ensure_card_locale(session, card_row.card_id, "en", translator=translator)
    ensure_card_locale(session, card_row.card_id, "zh-CN", translator=translator)
    locales = {row.locale: row for row in session.execute(select(ProductCardLocale)).scalars()}
    assert locales["en"].title == "Leakage Circuit Breaker"
    assert locales["zh-CN"].title == "[zh-CN] Leakage Circuit Breaker"


def test_generate_cards_for_job_limits_parallel_model_requests(
    session: Session,
    make_job_and_doc: Callable[..., tuple[ProcessingJob, SourceDocument]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Две карточки готовятся параллельно, а их сохранение остаётся последовательным."""
    job, document = make_job_and_doc("parallel.csv", sha_char="f")
    session.add_all(
        [
            Product(
                processing_job_id=job.id,
                entity_role=ProductEntityRole.STANDALONE_SELLABLE.value,
                title_raw=f"Product {number}",
            )
            for number in (1, 2)
        ]
    )
    session.commit()
    barrier = Barrier(2)

    class _Provider:
        provider_name = "test"

        def generate_structured(self, *, prompt: str, schema_name: str, payload: dict[str, Any]) -> dict[str, Any]:
            del prompt
            if schema_name == "GeneratedCardFields":
                barrier.wait(timeout=2)
                return {"title": payload["facts"]["title"], "used_facts": ["title"]}
            return {"path": "Other", "alternatives": []}

    monkeypatch.setattr(
        "app.services.job_pipeline.cards.build_text_provider",
        lambda _settings, **_kwargs: _Provider(),
    )
    monkeypatch.setattr("app.services.job_pipeline.cards.build_locales", lambda *_args, **_kwargs: [])
    settings = Settings(_env_file=None, openrouter_text_model="test", pipeline_max_cards=2)  # type: ignore[call-arg]
    count = generate_cards_for_job(
        session,
        settings,
        job=job,
        document_id=document.id,
        input_fp="parallel",
        max_cards=2,
        commit_progress=True,
    )
    assert count == 2
    assert session.query(ProductCard).count() == 2


def test_generate_cards_for_job_pauses_instead_of_using_template(
    session: Session,
    make_job_and_doc: Callable[..., tuple[ProcessingJob, SourceDocument]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """После исчерпания моделей карточка не создаётся автоматически по шаблону."""
    job, document = make_job_and_doc("rate-limit.csv", sha_char="g")
    session.add(
        Product(
            processing_job_id=job.id,
            entity_role=ProductEntityRole.STANDALONE_SELLABLE.value,
            title_raw="Rate limited product",
        )
    )
    session.commit()

    class _UnavailableProvider:
        provider_name = "test"

        def generate_structured(self, *, prompt: str, schema_name: str, payload: dict[str, Any]) -> dict[str, Any]:
            del prompt, schema_name, payload
            raise ProviderCycleExhausted("models unavailable")

    monkeypatch.setattr(
        "app.services.job_pipeline.cards.build_text_provider",
        lambda _settings, **_kwargs: _UnavailableProvider(),
    )
    settings = Settings(_env_file=None, openrouter_text_model="test", pipeline_max_cards=1)  # type: ignore[call-arg]
    with pytest.raises(ProviderCycleExhausted):
        generate_cards_for_job(
            session,
            settings,
            job=job,
            document_id=document.id,
            input_fp="rate-limit",
            max_cards=1,
            commit_progress=True,
        )
    assert session.query(ProductCard).count() == 0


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


def test_label_photo_is_not_chosen_over_hero(
    session: Session,
    make_job_and_doc: Callable[..., tuple[ProcessingJob, SourceDocument]],
) -> None:
    """Бирка может дать факты, но витринное фото остаётся главным."""
    from app.services.job_pipeline.matching import choose_primary_media_id

    job, label_doc = make_job_and_doc("lamp_label.jpg", sha_char="a", mime_type="image/jpeg", size_bytes=512)
    hero_doc = SourceDocument(
        processing_job_id=job.id,
        original_filename="lamp_front.jpg",
        detected_mime_type="image/jpeg",
        content_sha256="b" * 64,
        storage_key="quarantine/lamp_front.jpg",
        size_bytes=512,
    )
    session.add(hero_doc)
    product = Product(processing_job_id=job.id, entity_role="STANDALONE_SELLABLE", title_raw="Lamp")
    session.add(product)
    session.flush()
    blocks = [{"block_type": "image", "metadata": {"width": "1000", "height": "1000"}}]
    attach_source_image_media(session, job_id=job.id, document=label_doc, blocks=blocks)
    attach_source_image_media(session, job_id=job.id, document=hero_doc, blocks=blocks)
    media = list(session.execute(select(ProductMedia).where(ProductMedia.product_id == product.id)).scalars())
    assert {item.metadata_json["role"] for item in media} == {"label", "hero"}
    assert choose_primary_media_id(media) == next(item.id for item in media if item.metadata_json["role"] == "hero")


def test_cross_document_matching_merges_sku_and_media(
    session: Session,
    make_job_and_doc: Callable[..., tuple[ProcessingJob, SourceDocument]],
) -> None:
    """Текстовая строка и фото с тем же SKU становятся одним товаром с общей галереей."""
    job, document = make_job_and_doc("lamp.jpg", sha_char="4", mime_type="image/jpeg", size_bytes=512)
    text_product = Product(
        processing_job_id=job.id,
        entity_role=ProductEntityRole.STANDALONE_SELLABLE.value,
        title_raw="Desk Lamp",
        source_product_code="LAMP-12",
        attributes={"description": "Adjustable desk lamp"},
    )
    photo_product = Product(
        processing_job_id=job.id,
        entity_role=ProductEntityRole.STANDALONE_SELLABLE.value,
        title_raw="Lamp side view",
        source_product_code="LAMP-12",
    )
    session.add_all([text_product, photo_product])
    session.flush()
    media = ProductMedia(
        processing_job_id=job.id,
        product_id=photo_product.id,
        source_document_id=document.id,
        storage_key=document.storage_key,
        content_sha256=document.content_sha256,
    )
    session.add(media)
    session.flush()

    summary = match_and_merge_job_products(session, job_id=job.id, new_product_ids=[photo_product.id])
    assert summary.auto_merged == 1
    assert session.get(Product, photo_product.id) is None
    assert media.product_id == text_product.id
    assert text_product.attributes["description"] == "Adjustable desk lamp"


def test_similar_titles_require_user_decision(
    session: Session,
    make_job_and_doc: Callable[..., tuple[ProcessingJob, SourceDocument]],
) -> None:
    """Одинаковые названия без артикула требуют подтверждения и ответ действительно сливает товары."""
    job, _ = make_job_and_doc("items.txt", sha_char="5", size_bytes=512)
    first = Product(processing_job_id=job.id, entity_role="STANDALONE_SELLABLE", title_raw="Blue Chair")
    second = Product(processing_job_id=job.id, entity_role="STANDALONE_SELLABLE", title_raw="Blue Chair")
    session.add_all([first, second])
    session.flush()

    summary = match_and_merge_job_products(session, job_id=job.id, new_product_ids=[second.id])
    assert summary.conflicts == 1
    question = session.execute(
        select(UserClarification).where(UserClarification.processing_job_id == job.id)
    ).scalar_one()
    assert len(question.question_id) <= 64
    assert session.get(Product, second.id) is not None

    answer_clarification(session, question.question_id, answer_text="merge")
    resolve_clarification(session, question.question_id)
    assert session.get(Product, second.id) is None


def test_image_filename_sku_matches_text_product(
    session: Session,
    make_job_and_doc: Callable[..., tuple[ProcessingJob, SourceDocument]],
) -> None:
    """Фото с артикулом в имени связывается с товаром из текстового файла."""
    job, document = make_job_and_doc("LAMP-12_side.jpg", sha_char="6", mime_type="image/jpeg", size_bytes=512)
    text_product = Product(
        processing_job_id=job.id,
        entity_role="STANDALONE_SELLABLE",
        title_raw="Desk Lamp",
        source_product_code="LAMP-12",
    )
    photo_product = Product(
        processing_job_id=job.id,
        entity_role="STANDALONE_SELLABLE",
        title_raw="Lamp side view",
        source_product_code="IMG0001",
    )
    session.add_all([text_product, photo_product])
    session.flush()
    session.add(
        ProductMedia(
            processing_job_id=job.id,
            product_id=photo_product.id,
            source_document_id=document.id,
            storage_key=document.storage_key,
            content_sha256=document.content_sha256,
            metadata_json={"original_filename": "LAMP-12_side.jpg"},
        )
    )
    session.flush()

    result = match_and_merge_job_products(session, job_id=job.id, new_product_ids=[photo_product.id])
    assert result.auto_merged == 1
    assert session.get(Product, photo_product.id) is None


def test_text_uploaded_after_photo_matches_filename_sku(
    session: Session,
    make_job_and_doc: Callable[..., tuple[ProcessingJob, SourceDocument]],
) -> None:
    """Порядок загрузки файлов не влияет на сопоставление по артикулу в имени фото."""
    job, document = make_job_and_doc("LAMP-12_side.jpg", sha_char="8", mime_type="image/jpeg", size_bytes=512)
    photo_product = Product(
        processing_job_id=job.id,
        entity_role="STANDALONE_SELLABLE",
        title_raw="Lamp side view",
        source_product_code="IMG0001",
    )
    text_product = Product(
        processing_job_id=job.id,
        entity_role="STANDALONE_SELLABLE",
        title_raw="Desk Lamp",
        source_product_code="LAMP-12",
    )
    session.add_all([photo_product, text_product])
    session.flush()
    session.add(
        ProductMedia(
            processing_job_id=job.id,
            product_id=photo_product.id,
            source_document_id=document.id,
            storage_key=document.storage_key,
            content_sha256=document.content_sha256,
            metadata_json={"original_filename": "LAMP-12_side.jpg"},
        )
    )
    session.flush()

    result = match_and_merge_job_products(session, job_id=job.id, new_product_ids=[text_product.id])
    assert result.auto_merged == 1
    # Каталог (LAMP-12) — канон: photo-stub сливается в него, а не наоборот.
    assert session.get(Product, photo_product.id) is None
    assert session.get(Product, text_product.id) is not None
    assert text_product.source_product_code == "LAMP-12"
    media = session.execute(select(ProductMedia).where(ProductMedia.processing_job_id == job.id)).scalar_one()
    assert media.product_id == text_product.id


def test_pdf_embedded_image_attaches_to_single_product(
    session: Session,
    make_job_and_doc: Callable[..., tuple[ProcessingJob, SourceDocument]],
) -> None:
    """Встроенное изображение PDF сохраняется в хранилище и галерее товара."""
    from io import BytesIO

    from PIL import Image
    import pymupdf

    job, document = make_job_and_doc("catalog.pdf", sha_char="7", mime_type="application/pdf", size_bytes=512)
    product = Product(processing_job_id=job.id, entity_role="STANDALONE_SELLABLE", title_raw="Lamp")
    session.add(product)
    session.flush()
    image_buffer = BytesIO()
    Image.new("RGB", (40, 40), "red").save(image_buffer, format="PNG")
    pdf = pymupdf.open()
    page = pdf.new_page()
    page.insert_image(pymupdf.Rect(0, 0, 100, 100), stream=image_buffer.getvalue())
    content = pdf.tobytes()
    pdf.close()

    class _Storage:
        saved: list[str] = []

        def put_object_bytes(self, *, bucket: str, key: str, data: bytes, content_type: str) -> None:
            assert data and content_type == "image/png" and bucket
            self.saved.append(key)

    storage = _Storage()
    result = attach_embedded_images(
        session,
        Settings(_env_file=None),  # type: ignore[call-arg]
        document=document,
        content=content,
        new_product_ids=[product.id],
        storage=storage,  # type: ignore[arg-type]
    )
    assert result == 1
    assert len(storage.saved) == 1
    media = session.execute(select(ProductMedia).where(ProductMedia.product_id == product.id)).scalar_one()
    assert media.width == 40 and media.height == 40


@pytest.mark.parametrize(
    ("mime_type", "member"),
    [
        ("application/vnd.openxmlformats-officedocument.wordprocessingml.document", "word/media/image1.png"),
        ("application/vnd.openxmlformats-officedocument.presentationml.presentation", "ppt/media/image1.png"),
    ],
)
def test_office_embedded_images_are_extracted(mime_type: str, member: str) -> None:
    """Встроенные изображения DOCX и PPTX доступны этапу привязки медиа."""
    from io import BytesIO
    from zipfile import ZipFile

    archive_buffer = BytesIO()
    with ZipFile(archive_buffer, "w") as archive:
        archive.writestr(member, b"photo bytes")
    images = list(iter_embedded_images(archive_buffer.getvalue(), mime_type, Settings(_env_file=None)))  # type: ignore[call-arg]
    assert len(images) == 1
    assert images[0].locator == member


def test_manual_move_media_updates_both_card_galleries(
    session: Session,
    make_job_and_doc: Callable[..., tuple[ProcessingJob, SourceDocument]],
) -> None:
    """Ручной перенос фото обновляет связь и версии обеих карточек."""
    from uuid import uuid4

    job, document = make_job_and_doc("lamp.jpg", sha_char="9", mime_type="image/jpeg", size_bytes=512)
    first = Product(processing_job_id=job.id, entity_role="STANDALONE_SELLABLE", title_raw="Lamp")
    second = Product(processing_job_id=job.id, entity_role="STANDALONE_SELLABLE", title_raw="Chair")
    session.add_all([first, second])
    session.flush()
    media = ProductMedia(
        processing_job_id=job.id,
        product_id=first.id,
        source_document_id=document.id,
        storage_key=document.storage_key,
        content_sha256=document.content_sha256,
    )
    source_card = ProductCard(
        card_id=uuid4(),
        version=1,
        fingerprint="source",
        processing_job_id=job.id,
        product_id=first.id,
        payload={"media": {"primary": str(media.id), "excluded": []}},
    )
    target_card = ProductCard(
        card_id=uuid4(),
        version=1,
        fingerprint="target",
        processing_job_id=job.id,
        product_id=second.id,
        payload={"media": {"primary": None, "excluded": []}},
    )
    session.add_all([media, source_card, target_card])
    session.flush()

    move_card_media(source_card.card_id, media.id, MoveMediaRequest(target_card_id=target_card.card_id), session)
    session.expire_all()
    source_latest = session.execute(
        select(ProductCard).where(ProductCard.card_id == source_card.card_id, ProductCard.is_latest.is_(True))
    ).scalar_one()
    target_latest = session.execute(
        select(ProductCard).where(ProductCard.card_id == target_card.card_id, ProductCard.is_latest.is_(True))
    ).scalar_one()
    assert media.product_id == second.id
    assert source_latest.payload["media"]["primary"] is None
    assert target_latest.payload["media"]["primary"] == str(media.id)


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
