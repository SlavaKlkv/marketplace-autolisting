"""SKU-filename media reconcile: фото AUD-001.jpg не должно оставаться отдельной карточкой."""

from __future__ import annotations

from collections.abc import Callable
from decimal import Decimal

from sqlalchemy.orm import Session

from app.models import ProcessingJob, Product, ProductMedia, SourceDocument
from app.schemas.enums import ProductEntityRole
from app.services.job_pipeline.media_reconcile import (
    find_catalog_product_for_image_filename,
    is_card_suppressed,
    reconcile_sku_named_media,
)


def test_reconcile_moves_photo_media_to_catalog_sku(
    session: Session,
    make_job_and_doc: Callable[..., tuple[ProcessingJob, SourceDocument]],
) -> None:
    job, doc = make_job_and_doc("AUD-001.jpg", sha_char="a", mime_type="image/jpeg", size_bytes=100)
    catalog = Product(
        processing_job_id=job.id,
        entity_role=ProductEntityRole.STANDALONE_SELLABLE.value,
        source_product_code="AUD-001",
        title_raw="Wireless Over-Ear Headphones",
        source_price_amount=Decimal("149.9"),
        source_price_currency="USD",
        attributes={},
        source_metadata_raw={},
    )
    photo = Product(
        processing_job_id=job.id,
        entity_role=ProductEntityRole.STANDALONE_SELLABLE.value,
        manufacturer_model_code="HD-590",
        title_raw="Sennheiser HD 590 Headphones",
        attributes={},
        source_metadata_raw={"row_indexes": [0]},
    )
    session.add_all([catalog, photo])
    session.flush()
    media = ProductMedia(
        processing_job_id=job.id,
        product_id=photo.id,
        source_document_id=doc.id,
        storage_key="aud-001.jpg",
        content_sha256="b" * 64,
        mime_type="image/jpeg",
        is_exact_duplicate=False,
        metadata_json={},
    )
    session.add(media)
    session.flush()

    result = reconcile_sku_named_media(session, job_id=job.id)
    session.flush()

    assert result.media_relinked == 1
    assert result.products_suppressed == 1
    assert media.product_id == catalog.id
    assert is_card_suppressed(photo)
    assert find_catalog_product_for_image_filename(session, job_id=job.id, filename="AUD-001.jpg") == catalog


def test_reconcile_suppresses_vlm_identity_promoted_to_sku(
    session: Session,
    make_job_and_doc: Callable[..., tuple[ProcessingJob, SourceDocument]],
) -> None:
    """После identity enrichment VLM model→SKU фото всё ещё suppress'ится по имени файла."""
    job, doc = make_job_and_doc("AUD-001.jpg", sha_char="e", mime_type="image/jpeg", size_bytes=100)
    catalog = Product(
        processing_job_id=job.id,
        entity_role=ProductEntityRole.STANDALONE_SELLABLE.value,
        source_product_code="AUD-001",
        title_raw="Wireless Over-Ear Headphones",
        source_price_amount=Decimal("149.9"),
        source_price_currency="USD",
        attributes={},
        source_metadata_raw={},
    )
    photo = Product(
        processing_job_id=job.id,
        entity_role=ProductEntityRole.STANDALONE_SELLABLE.value,
        source_product_code="HD 590",
        manufacturer_model_code="HD-590",
        title_raw="Sennheiser HD 590 Over-ear Headphones",
        attributes={},
        source_metadata_raw={
            "row_indexes": [0],
            "filename_sku": "AUD-001",
            "origin_image_document_id": str(doc.id),
        },
    )
    session.add_all([catalog, photo])
    session.flush()

    result = reconcile_sku_named_media(session, job_id=job.id)
    session.flush()

    assert result.products_suppressed >= 1
    assert is_card_suppressed(photo)
