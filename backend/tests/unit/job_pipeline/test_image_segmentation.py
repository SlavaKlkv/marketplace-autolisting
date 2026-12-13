"""Тесты сегментации изображений по `box_2d`, очистки фона (`rembg`) и привязки к комплектациям."""

from __future__ import annotations

from io import BytesIO
import json
import sys
import types
from uuid import uuid4

from PIL import Image
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.models import ProcessingJob, Product, ProductMedia, ProductVariant, SourceDocument, UserClarification
from app.providers.vlm.parsing import parse_vlm_page_json
from app.services.clarification import answer_clarification, create_clarification, resolve_clarification
from app.services.job_pipeline.embedded_media import attach_embedded_images
from app.services.job_pipeline.image_segmentation import (
    clean_product_image,
    crop_image_region,
    match_region_to_products,
)
from app.services.job_pipeline.matching import choose_primary_media_id


def _make_jpeg(width: int = 400, height: int = 300, color: tuple[int, int, int] = (200, 120, 80)) -> bytes:
    img = Image.new("RGB", (width, height), color)
    buf = BytesIO()
    img.save(buf, format="JPEG")
    return buf.getvalue()


def _make_rgba_cutout(width: int = 200, height: int = 200) -> bytes:
    img = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    for x in range(50, 150):
        for y in range(40, 160):
            img.putpixel((x, y), (100, 150, 200, 255))
    buf = BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


class _MemoryStorage:
    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}

    def put_object_bytes(self, *, bucket: str, key: str, data: bytes, content_type: str) -> None:
        self.objects[f"{bucket}/{key}"] = data


def test_parse_vlm_page_json_extracts_products_and_image_regions() -> None:
    payload = json.dumps(
        {
            "products": [{"title": "Cabinet 620-80", "model_code": "620-80"}],
            "image_regions": [
                {
                    "box_2d": [100, 50, 600, 480],
                    "product_codes": ["620-80", "620-90"],
                    "variant_hint": "80cm gray",
                    "role": "main",
                    "confidence": 0.92,
                    "visual_summary": "bathroom cabinet",
                },
                {"box_2d": [0, 0, 10, 10], "role": "noise"},  # слишком мелкий — отбросится
                {"box_2d": [500, 500, 400, 400]},  # невалидный
            ],
        }
    )
    products, regions = parse_vlm_page_json(payload, model="gemini-test")
    assert len(products) == 1
    assert len(regions) == 1
    assert regions[0]["box_2d"] == [100, 50, 600, 480]
    assert regions[0]["product_codes"] == ["620-80", "620-90"]
    assert regions[0]["variant_hint"] == "80cm gray"
    assert regions[0]["role"] == "main"


def test_crop_image_region_valid_and_too_small() -> None:
    img_bytes = _make_jpeg(400, 300)
    cropped = crop_image_region(img_bytes, [100, 100, 600, 600])
    assert cropped is not None
    with Image.open(BytesIO(cropped)) as result:
        assert result.width >= 150 and result.height >= 120
    assert crop_image_region(img_bytes, [0, 0, 10, 10]) is None
    assert crop_image_region(img_bytes, [500, 500, 400, 400]) is None


def test_clean_product_image_uses_rembg_and_skips_schemes(monkeypatch: pytest.MonkeyPatch) -> None:
    src = _make_jpeg(200, 200)
    # Для dimension_scheme фон не удаляется
    same, applied = clean_product_image(src, role="dimension_scheme", remove_background=True)
    assert same == src and applied is False

    # С моком rembg.remove вырезанный объект центрируется на белом фоне
    fake_rembg = types.SimpleNamespace(remove=lambda _data: _make_rgba_cutout(200, 200))
    monkeypatch.setitem(sys.modules, "rembg", fake_rembg)
    cleaned, applied = clean_product_image(src, role="main", remove_background=True)
    assert applied is True
    with Image.open(BytesIO(cleaned)) as out:
        assert out.mode == "RGB"
        px = out.getpixel((0, 0))
        assert isinstance(px, tuple) and all(c >= 245 for c in px)


def test_match_region_to_products_series_and_variant_hint() -> None:
    job_id = uuid4()
    p1 = Product(id=uuid4(), processing_job_id=job_id, source_product_code="620-80", title_raw="620-80 Cabinet")
    p2 = Product(id=uuid4(), processing_job_id=job_id, source_product_code="620-90", title_raw="620-90 Cabinet")
    p3 = Product(id=uuid4(), processing_job_id=job_id, source_product_code="615-80", title_raw="615-80 Cabinet")
    v_gray = ProductVariant(
        id=uuid4(),
        product_id=p1.id,
        source_product_code="620-80-GRY",
        title_raw="80cm gray",
        color="gray",
        configuration="with mirror",
    )
    v_white = ProductVariant(
        id=uuid4(),
        product_id=p1.id,
        source_product_code="620-80-WHT",
        title_raw="80cm white",
        color="white",
        configuration="without mirror",
    )

    # Серийное совпадение 620 -> оба товара 620-80 и 620-90
    res_series = match_region_to_products(
        {"product_codes": ["620"], "confidence": 0.9, "variant_hint": "gray"},
        [p1, p2, p3],
        {p1.id: [v_gray, v_white]},
    )
    assert res_series.needs_clarification is False
    assert set(res_series.product_ids) == {p1.id, p2.id}
    assert res_series.variant_ids[p1.id] == v_gray.id

    # Низкая уверенность -> clarification
    res_low = match_region_to_products(
        {"product_codes": ["620-80"], "confidence": 0.4},
        [p1, p2],
    )
    assert res_low.needs_clarification is True


def test_choose_primary_media_prefers_main_over_kit_part_and_scheme() -> None:
    job_id = uuid4()
    prod_id = uuid4()
    m_scheme = ProductMedia(
        id=uuid4(),
        processing_job_id=job_id,
        product_id=prod_id,
        storage_key="k1",
        content_sha256="h1",
        width=1200,
        height=1200,
        metadata_json={"role": "dimension_scheme"},
    )
    m_part = ProductMedia(
        id=uuid4(),
        processing_job_id=job_id,
        product_id=prod_id,
        storage_key="k2",
        content_sha256="h2",
        width=1000,
        height=1000,
        metadata_json={"role": "kit_part"},
    )
    m_main = ProductMedia(
        id=uuid4(),
        processing_job_id=job_id,
        product_id=prod_id,
        storage_key="k3",
        content_sha256="h3",
        width=800,
        height=800,
        metadata_json={"role": "main"},
    )
    assert choose_primary_media_id([m_scheme, m_part, m_main]) == m_main.id


def test_attach_segmented_regions_and_multi_select_or_skip_clarification(
    session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    job = ProcessingJob(workflow_status="PROCESSING", processing_outcome="IN_PROGRESS")
    session.add(job)
    session.flush()
    doc = SourceDocument(
        processing_job_id=job.id,
        original_filename="catalog.jpg",
        declared_mime_type="image/jpeg",
        detected_mime_type="image/jpeg",
        content_sha256="a" * 64,
        storage_key="src/catalog.jpg",
    )
    p1 = Product(
        processing_job_id=job.id,
        entity_role="PRODUCT",
        source_product_code="620-80",
        title_raw="620-80 Cabinet",
    )
    p2 = Product(
        processing_job_id=job.id,
        entity_role="PRODUCT",
        source_product_code="620-90",
        title_raw="620-90 Cabinet",
    )
    session.add_all([doc, p1, p2])
    session.flush()

    settings = Settings()
    storage = _MemoryStorage()
    # Отключаем rembg в этом тесте через monkeypatch clean_product_image
    monkeypatch.setattr(
        "app.services.job_pipeline.embedded_media.clean_product_image",
        lambda data, **_kw: (data, False),
    )

    regions = {
        "catalog.jpg": [
            {
                "box_2d": [50, 50, 450, 450],
                "product_codes": ["620-80"],
                "role": "main",
                "confidence": 0.95,
            },
            {
                "box_2d": [500, 50, 900, 450],
                "product_codes": [],
                "role": "detail",
                "confidence": 0.4,
                "visual_summary": "mirror closeup",
            },
            {
                "box_2d": [50, 500, 450, 900],
                "product_codes": [],
                "role": "noise",
                "confidence": 0.9,
            },
        ]
    }
    count = attach_embedded_images(
        session,
        settings,
        document=doc,
        content=_make_jpeg(600, 600),
        new_product_ids=[p1.id, p2.id],
        storage=storage,  # type: ignore[arg-type]
        vlm_image_regions=regions,
    )
    assert count == 2  # noise пропущен, 1 привязан, 1 ушёл в clarification

    clar = session.execute(select(UserClarification).where(UserClarification.processing_job_id == job.id)).scalar_one()
    assert any(opt.get("action") == "skip" for opt in clar.answer_options)

    # Проверяем мультивыбор (привязка к p1 и p2 сразу)
    answer_clarification(session, clar.question_id, answer_text=f"{p1.id},{p2.id}")
    resolve_clarification(session, clar.question_id)
    p2_media = list(session.execute(select(ProductMedia).where(ProductMedia.product_id == p2.id)).scalars())
    assert len(p2_media) == 1

    # Проверяем skip на отдельном clarification
    extra_media = ProductMedia(
        processing_job_id=job.id,
        product_id=None,
        source_document_id=doc.id,
        storage_key="k-skip",
        content_sha256="h-skip",
        width=100,
        height=100,
        metadata_json={},
    )
    session.add(extra_media)
    session.flush()
    skip_clar = create_clarification(
        session,
        processing_job_id=job.id,
        question_id=f"media-assign:{extra_media.id}",
        scope_type="media",
        scope_entity_ids=[str(extra_media.id)],
        target_field="media",
        reason="AMBIGUOUS_MEDIA_ASSOCIATION",
        question_text="К какому товару?",
        is_blocking=False,
        answer_options=[{"product_id": str(p1.id), "label": "p1"}, {"action": "skip", "label": "Пропустить"}],
    )
    answer_clarification(session, skip_clar.question_id, answer_text="skip")
    resolve_clarification(session, skip_clar.question_id)
    session.refresh(extra_media)
    assert extra_media.metadata_json.get("ignored") is True
