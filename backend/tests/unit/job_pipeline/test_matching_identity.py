"""Сильная идентичность (SKU/GTIN) важнее шумных model_code из разных источников."""

from __future__ import annotations

from collections.abc import Callable
from decimal import Decimal
from types import SimpleNamespace

from sqlalchemy.orm import Session

from app.models import ProcessingJob, Product, SourceDocument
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


def test_synthetic_img_sku_not_card_eligible() -> None:
    from app.services.job_pipeline.cards import _is_card_eligible

    product = SimpleNamespace(
        entity_role=ProductEntityRole.STANDALONE_SELLABLE.value,
        source_product_code="IMG0001",
        title_raw="ru ar",
        title_normalized=None,
        source_price_amount=None,
        source_metadata_raw={},
    )
    assert _is_card_eligible(product, {"title": "ru ar", "sku": "IMG0001"}) is False  # type: ignore[arg-type]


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
