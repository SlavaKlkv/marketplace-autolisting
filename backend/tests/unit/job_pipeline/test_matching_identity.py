"""Сильная идентичность (SKU/GTIN) важнее шумных model_code из разных источников."""

from __future__ import annotations

from collections.abc import Callable
from decimal import Decimal
from types import SimpleNamespace

from sqlalchemy.orm import Session

from app.models import ProcessingJob, Product, ProductMedia, SourceDocument
from app.schemas.enums import ProductEntityRole
from app.services.job_pipeline.matching import (
    collapse_exact_identity_duplicates,
    match_and_merge_job_products,
)
from app.services.job_pipeline.matching_scores import _deterministic_score


def test_exact_sku_beats_conflicting_model_codes() -> None:
    left = SimpleNamespace(
        gtin=None,
        brand_name=None,
        source_product_code="AUD-001",
        manufacturer_model_code="NV-AUD-001",
        title_raw="Wireless Over-Ear Headphones",
        title_normalized=None,
    )
    right = SimpleNamespace(
        gtin=None,
        brand_name=None,
        source_product_code="AUD-001",
        manufacturer_model_code="AUD-001",
        title_raw="Wireless Over-Ear Headphones",
        title_normalized=None,
    )
    score = _deterministic_score(left, right)  # type: ignore[arg-type]
    assert score is not None
    assert score[0] == Decimal("0.98")


def test_collapse_merges_same_sku_across_docs(
    session: Session,
    make_job_and_doc: Callable[..., tuple[ProcessingJob, SourceDocument]],
) -> None:
    job, _ = make_job_and_doc("catalog.xlsx", sha_char="c", size_bytes=128)
    catalog = Product(
        processing_job_id=job.id,
        entity_role=ProductEntityRole.STANDALONE_SELLABLE.value,
        source_product_code="AUD-001",
        manufacturer_model_code="NV-AUD-001",
        title_raw="Wireless Over-Ear Headphones",
        source_price_amount=Decimal("149.9"),
        source_price_currency="USD",
        attributes={},
        source_metadata_raw={},
    )
    price = Product(
        processing_job_id=job.id,
        entity_role=ProductEntityRole.STANDALONE_SELLABLE.value,
        source_product_code="AUD-001",
        manufacturer_model_code="AUD-001",
        title_raw="Wireless Over-Ear Headphones",
        attributes={},
        source_metadata_raw={},
    )
    session.add_all([catalog, price])
    session.flush()

    merged = collapse_exact_identity_duplicates(session, job_id=job.id)
    session.flush()

    assert merged == 1
    assert session.get(Product, price.id) is None
    assert session.get(Product, catalog.id) is not None


def test_thin_img_stub_not_card_eligible_but_meaningful_photo_is() -> None:
    from app.services.job_pipeline.cards import _is_card_eligible

    thin = SimpleNamespace(
        entity_role=ProductEntityRole.STANDALONE_SELLABLE.value,
        source_product_code="IMG0001",
        title_raw="ru ar",
        title_normalized=None,
        source_price_amount=None,
        source_metadata_raw={},
    )
    meaningful = SimpleNamespace(
        entity_role=ProductEntityRole.STANDALONE_SELLABLE.value,
        source_product_code="IMG0001",
        title_raw="modern chair",
        title_normalized="modern chair",
        source_price_amount=None,
        source_metadata_raw={},
    )
    page = SimpleNamespace(
        entity_role=ProductEntityRole.STANDALONE_SELLABLE.value,
        source_product_code="P0001",
        title_raw="scan — page 1",
        title_normalized=None,
        source_price_amount=None,
        source_metadata_raw={},
    )
    assert _is_card_eligible(thin, {"title": "ru ar", "sku": "IMG0001"}) is False  # type: ignore[arg-type]
    assert _is_card_eligible(meaningful, {"title": "modern chair", "sku": "IMG0001"}) is True  # type: ignore[arg-type]
    assert _is_card_eligible(page, {"title": "scan — page 1", "sku": "P0001"}) is True  # type: ignore[arg-type]


def test_match_and_merge_auto_merges_conflicting_models(
    session: Session,
    make_job_and_doc: Callable[..., tuple[ProcessingJob, SourceDocument]],
) -> None:
    job, _ = make_job_and_doc("price.csv", sha_char="d", size_bytes=64)
    first = Product(
        processing_job_id=job.id,
        entity_role=ProductEntityRole.STANDALONE_SELLABLE.value,
        source_product_code="KIT-002",
        manufacturer_model_code="NV-KIT-002",
        title_raw="Pour-Over Glass Coffee Dripper Set",
        attributes={},
        source_metadata_raw={},
    )
    second = Product(
        processing_job_id=job.id,
        entity_role=ProductEntityRole.STANDALONE_SELLABLE.value,
        source_product_code="KIT-002",
        manufacturer_model_code="KIT-002",
        title_raw="Pour-Over Glass Coffee Dripper Set",
        attributes={},
        source_metadata_raw={},
    )
    session.add_all([first, second])
    session.flush()

    summary = match_and_merge_job_products(session, job_id=job.id, new_product_ids=[second.id])
    assert summary.auto_merged == 1
    assert session.get(Product, second.id) is None


def test_photo_catalog_pair_auto_merges_below_default_threshold(
    session: Session,
    make_job_and_doc: Callable[..., tuple[ProcessingJob, SourceDocument]],
) -> None:
    """Фото↔каталог с LLM confidence 0.84 сливается (порог 0.80), без clarification."""
    from app.services.job_pipeline.matching_scores import _is_photo_catalog_pair

    job, _ = make_job_and_doc("oppo.xlsx", sha_char="e", size_bytes=96)
    catalog = Product(
        processing_job_id=job.id,
        entity_role=ProductEntityRole.STANDALONE_SELLABLE.value,
        source_product_code="SMA-OPP-OPP-127",
        brand_name="Oppo",
        title_raw="Listing row from spreadsheet",
        source_price_amount=Decimal("299.99"),
        source_price_currency="USD",
        attributes={},
        source_metadata_raw={},
    )
    photo = Product(
        processing_job_id=job.id,
        entity_role=ProductEntityRole.STANDALONE_SELLABLE.value,
        source_product_code=None,
        brand_name=None,
        title_raw="Rear view gradient smartphone",
        attributes={},
        source_metadata_raw={"origin_image_document_id": "11111111-1111-1111-1111-111111111111"},
    )
    session.add_all([catalog, photo])
    session.flush()

    class _SoftPhotoMatchProvider:
        provider_name = "test-photo-match"

        def generate_structured(self, **kwargs: object) -> dict[str, object]:
            return {
                "matched_product_id": str(catalog.id),
                "confidence": 0.84,
                "rationale": "Photo is another angle of the catalog Oppo K1",
            }

    assert _is_photo_catalog_pair(catalog, photo) is True
    summary = match_and_merge_job_products(
        session,
        job_id=job.id,
        new_product_ids=[photo.id],
        provider=_SoftPhotoMatchProvider(),
    )
    assert summary.auto_merged == 1
    assert session.get(Product, photo.id) is None
    assert session.get(Product, catalog.id) is not None


def test_filename_model_with_brand_scores_photo() -> None:
    from app.services.job_pipeline.matching_scores import _filename_match_score

    catalog = SimpleNamespace(
        source_product_code="SMA-OPP-OPP-127",
        manufacturer_model_code="K1",
        brand_name="Oppo",
    )
    score = _filename_match_score(catalog, ["oppo-k1-photo-01.jpg"])  # type: ignore[arg-type]
    assert score is not None
    assert score[0] == Decimal("0.90")


def test_filename_series_merges_photo_angles(
    session: Session,
    make_job_and_doc: Callable[..., tuple[ProcessingJob, SourceDocument]],
) -> None:
    """oppo-k1-photo-01 ↔ oppo-k1-photo-02 — одна серия имён → AUTO_MERGED без LLM."""
    from app.services.job_pipeline.matching_scores import _filename_series_match_score

    assert _filename_series_match_score(["oppo-k1-photo-01.jpg"], ["oppo-k1-photo-04.tiff"]) is not None
    assert _filename_series_match_score(["catalog.pdf"], ["catalog.pdf"]) is None
    assert _filename_series_match_score(["oppo-k1.jpg"], ["oppo-k1.png"]) is None

    job, doc1 = make_job_and_doc("oppo-k1-photo-01.jpg", sha_char="f", mime_type="image/jpeg", size_bytes=64)
    doc2 = SourceDocument(
        processing_job_id=job.id,
        original_filename="oppo-k1-photo-02.png",
        declared_mime_type="image/png",
        detected_mime_type="image/png",
        source_format="PNG",
        size_bytes=64,
        content_sha256="g" * 64,
        storage_key=f"quarantine/{job.id}/photo2.png",
        version=1,
        scan_status="CLEAN",
        source_metadata_raw={},
    )
    first = Product(
        processing_job_id=job.id,
        entity_role=ProductEntityRole.STANDALONE_SELLABLE.value,
        brand_name="OPPO",
        title_raw="OPPO smartphone with blue-to-pink gradient back",
        attributes={},
        source_metadata_raw={},
    )
    second = Product(
        processing_job_id=job.id,
        entity_role=ProductEntityRole.STANDALONE_SELLABLE.value,
        title_raw="Smartphone with waterdrop notch",
        attributes={},
        source_metadata_raw={},
    )
    session.add_all([doc2, first, second])
    session.flush()
    session.add_all(
        [
            ProductMedia(
                processing_job_id=job.id,
                product_id=first.id,
                source_document_id=doc1.id,
                storage_key=doc1.storage_key,
                content_sha256=doc1.content_sha256,
                metadata_json={"original_filename": "oppo-k1-photo-01.jpg"},
            ),
            ProductMedia(
                processing_job_id=job.id,
                product_id=second.id,
                source_document_id=doc2.id,
                storage_key=doc2.storage_key,
                content_sha256=doc2.content_sha256,
                metadata_json={"original_filename": "oppo-k1-photo-02.png"},
            ),
        ]
    )
    session.flush()

    summary = match_and_merge_job_products(session, job_id=job.id, new_product_ids=[second.id])
    assert summary.auto_merged == 1
    assert session.get(Product, second.id) is None
    assert session.get(Product, first.id) is not None


def test_photo_angle_pair_uses_soft_threshold(
    session: Session,
    make_job_and_doc: Callable[..., tuple[ProcessingJob, SourceDocument]],
) -> None:
    """Два VLM photo-stub с LLM 0.82 сливаются (порог 0.80 для ракурсов)."""
    from app.services.job_pipeline.matching_scores import _is_photo_angle_pair

    job, _ = make_job_and_doc("a.jpg", sha_char="h", mime_type="image/jpeg", size_bytes=32)
    left = Product(
        processing_job_id=job.id,
        entity_role=ProductEntityRole.STANDALONE_SELLABLE.value,
        brand_name="OPPO",
        title_raw="OPPO smartphone rear gradient",
        attributes={},
        source_metadata_raw={"origin_image_document_id": "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"},
    )
    right = Product(
        processing_job_id=job.id,
        entity_role=ProductEntityRole.STANDALONE_SELLABLE.value,
        title_raw="Front waterdrop notch smartphone",
        attributes={},
        source_metadata_raw={"origin_image_document_id": "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"},
    )
    session.add_all([left, right])
    session.flush()

    class _AngleProvider:
        provider_name = "test-angles"

        def generate_structured(self, **kwargs: object) -> dict[str, object]:
            return {
                "matched_product_id": str(left.id),
                "confidence": 0.82,
                "rationale": "Same phone, different angle",
            }

    assert _is_photo_angle_pair(left, right) is True
    summary = match_and_merge_job_products(
        session,
        job_id=job.id,
        new_product_ids=[right.id],
        provider=_AngleProvider(),
    )
    assert summary.auto_merged == 1
    assert session.get(Product, right.id) is None


def test_photo_angle_exact_title_auto_merges() -> None:
    """Одинаковое название у двух photo-stub — ракурсы одного товара (выше порога фото 0.80)."""
    left = SimpleNamespace(
        gtin=None,
        brand_name=None,
        source_product_code=None,
        manufacturer_model_code=None,
        title_raw="Black low-top sneakers",
        title_normalized="black low-top sneakers",
        source_price_amount=None,
        source_metadata_raw={"origin_image_document_id": "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"},
    )
    right = SimpleNamespace(
        gtin=None,
        brand_name=None,
        source_product_code=None,
        manufacturer_model_code=None,
        title_raw="Black low-top sneakers",
        title_normalized="black low-top sneakers",
        source_price_amount=None,
        source_metadata_raw={"origin_image_document_id": "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"},
    )
    score = _deterministic_score(left, right)  # type: ignore[arg-type]
    assert score is not None
    assert score[0] >= Decimal("0.80")


def test_tokenize_stems_plural_tokens() -> None:
    """sneakers/sneaker и laptops/laptop сходятся после стемминга множественного числа."""
    from app.services.job_pipeline.matching_scores import _tokenize

    assert _tokenize("Black low-top sneakers") == _tokenize("Black low-top sneaker")
    assert _tokenize("Silver laptops") == _tokenize("Silver laptop")
