"""Галерея: один исходный файл не даёт два одинаковых товарных фото."""

from __future__ import annotations

from collections.abc import Callable
from uuid import uuid4

from sqlalchemy.orm import Session

from app.api.v1.cards.mappers import media_for_card
from app.models import ProcessingJob, Product, ProductCard, ProductMedia, SourceDocument
from app.schemas.enums import ProductEntityRole
from app.services.job_pipeline.media_gallery import (
    gallery_visible_media,
    suppress_pipeline_archive_media,
)


def _product(session: Session, job: ProcessingJob) -> Product:
    product = Product(
        processing_job_id=job.id,
        entity_role=ProductEntityRole.STANDALONE_SELLABLE.value,
        source_product_code="AUD-001",
        manufacturer_model_code="HD-590",
        title_raw="Sennheiser HD 590",
        attributes={},
        source_metadata_raw={},
    )
    session.add(product)
    session.flush()
    return product


def test_gallery_hides_source_document_when_vlm_crop_exists(
    session: Session,
    make_job_and_doc: Callable[..., tuple[ProcessingJob, SourceDocument]],
) -> None:
    """Quarantine SOURCE_DOCUMENT + VLM crop одного файла → в галерее один кадр."""
    job, document = make_job_and_doc("AUD-001.jpg", sha_char="a", mime_type="image/jpeg")
    product = _product(session, job)

    archive = ProductMedia(
        processing_job_id=job.id,
        product_id=product.id,
        source_document_id=document.id,
        storage_key=document.storage_key,
        content_sha256=document.content_sha256,
        mime_type="image/jpeg",
        width=800,
        height=600,
        metadata_json={"source": "SOURCE_DOCUMENT", "role": "product", "original_filename": "AUD-001.jpg"},
    )
    crop = ProductMedia(
        processing_job_id=job.id,
        product_id=product.id,
        source_document_id=document.id,
        storage_key=f"media/{job.id}/{document.id}/segmented/crop.jpg",
        content_sha256="b" * 64,
        mime_type="image/jpeg",
        width=700,
        height=500,
        metadata_json={"source": "VLM_SEGMENTED_CROP", "role": "main"},
    )
    session.add_all([archive, crop])
    session.flush()

    assert [row.id for row in gallery_visible_media([archive, crop])] == [crop.id]

    card = ProductCard(
        card_id=uuid4(),
        version=1,
        fingerprint="fp-gallery-1",
        processing_job_id=job.id,
        product_id=product.id,
        approval_status="PENDING",
        payload={"media": {"primary": str(crop.id), "excluded": []}, "facts": {"sku": "AUD-001"}},
        source_metadata_raw={},
        is_latest=True,
    )
    session.add(card)
    session.flush()

    mapped = media_for_card(session, card)
    assert len(mapped) == 1
    assert mapped[0].id == crop.id
    assert mapped[0].is_primary is True


def test_gallery_keeps_source_when_no_derived(
    session: Session,
    make_job_and_doc: Callable[..., tuple[ProcessingJob, SourceDocument]],
) -> None:
    """Без кропа исходник остаётся единственным товарным фото."""
    job, document = make_job_and_doc("solo.jpg", sha_char="c", mime_type="image/jpeg")
    product = _product(session, job)
    archive = ProductMedia(
        processing_job_id=job.id,
        product_id=product.id,
        source_document_id=document.id,
        storage_key=document.storage_key,
        content_sha256=document.content_sha256,
        mime_type="image/jpeg",
        metadata_json={"source": "SOURCE_DOCUMENT", "role": "product"},
    )
    session.add(archive)
    session.flush()
    assert [row.id for row in gallery_visible_media([archive])] == [archive.id]


def test_gallery_keeps_multiple_regions_from_same_document(
    session: Session,
    make_job_and_doc: Callable[..., tuple[ProcessingJob, SourceDocument]],
) -> None:
    """Несколько VLM-регионов одного листа — разные товарные кадры, архив скрыт."""
    job, document = make_job_and_doc("sheet.jpg", sha_char="d", mime_type="image/jpeg")
    product = _product(session, job)
    archive = ProductMedia(
        processing_job_id=job.id,
        product_id=product.id,
        source_document_id=document.id,
        storage_key=document.storage_key,
        content_sha256=document.content_sha256,
        mime_type="image/jpeg",
        metadata_json={"source": "SOURCE_DOCUMENT", "role": "product"},
    )
    region_a = ProductMedia(
        processing_job_id=job.id,
        product_id=product.id,
        source_document_id=document.id,
        storage_key=f"media/{job.id}/a.jpg",
        content_sha256="e" * 64,
        mime_type="image/jpeg",
        metadata_json={"source": "VLM_SEGMENTED_CROP", "role": "main"},
    )
    region_b = ProductMedia(
        processing_job_id=job.id,
        product_id=product.id,
        source_document_id=document.id,
        storage_key=f"media/{job.id}/b.jpg",
        content_sha256="f" * 64,
        mime_type="image/jpeg",
        metadata_json={"source": "VLM_SEGMENTED_CROP", "role": "detail"},
    )
    session.add_all([archive, region_a, region_b])
    session.flush()
    visible_ids = {row.id for row in gallery_visible_media([archive, region_a, region_b])}
    assert visible_ids == {region_a.id, region_b.id}


def test_suppress_pipeline_archive_marks_source_duplicate(
    session: Session,
    make_job_and_doc: Callable[..., tuple[ProcessingJob, SourceDocument]],
) -> None:
    """После сегментации SOURCE_DOCUMENT помечается как служебный дубль."""
    job, document = make_job_and_doc("AUD-001.jpg", sha_char="g", mime_type="image/jpeg")
    product = _product(session, job)
    archive = ProductMedia(
        processing_job_id=job.id,
        product_id=product.id,
        source_document_id=document.id,
        storage_key=document.storage_key,
        content_sha256=document.content_sha256,
        mime_type="image/jpeg",
        metadata_json={"source": "SOURCE_DOCUMENT", "role": "product"},
    )
    crop = ProductMedia(
        processing_job_id=job.id,
        product_id=product.id,
        source_document_id=document.id,
        storage_key=f"media/{job.id}/crop.jpg",
        content_sha256="h" * 64,
        mime_type="image/jpeg",
        metadata_json={"source": "VLM_SEGMENTED_CROP", "role": "main"},
    )
    session.add_all([archive, crop])
    session.flush()

    assert suppress_pipeline_archive_media(session, document_id=document.id) == 1
    session.refresh(archive)
    assert archive.is_exact_duplicate is True
    assert archive.derived_from_media_id == crop.id
    assert archive.metadata_json.get("gallery_hidden") is True
