"""Тесты сегментации изображений по `box_2d` и привязки к комплектациям."""

from __future__ import annotations

from io import BytesIO
import json
from uuid import uuid4

from PIL import Image
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.models import ProcessingJob, Product, ProductMedia, ProductVariant, SourceDocument, UserClarification
from app.providers.vlm.parsing import parse_vlm_page_json
from app.services.clarification import answer_clarification, create_clarification, resolve_clarification
from app.services.job_pipeline.embedded_media import attach_embedded_images
from app.services.job_pipeline.image_segmentation import (
    crop_image_region,
    looks_like_text_crop,
    match_region_to_products,
    pad_to_card_aspect,
    trim_text_margins,
)
from app.services.job_pipeline.matching import choose_primary_media_id


def _make_jpeg(width: int = 400, height: int = 300, color: tuple[int, int, int] = (200, 120, 80)) -> bytes:
    img = Image.new("RGB", (width, height), color)
    buf = BytesIO()
    img.save(buf, format="JPEG")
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


def test_attach_segmented_regions_and_multi_select_or_skip_clarification(session: Session) -> None:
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


def test_match_region_prefers_document_products_without_codes() -> None:
    """Коллаж ракурсов: регион без кодов при нескольких товарах в задаче берёт товар своего документа."""
    job_id = uuid4()
    laptop = Product(
        id=uuid4(),
        processing_job_id=job_id,
        source_product_code=None,
        title_raw="Silver laptop computer",
    )
    sneaker = Product(
        id=uuid4(),
        processing_job_id=job_id,
        source_product_code=None,
        title_raw="Black low-top sneakers",
    )
    region = {"confidence": 0.9, "role": "angle", "visual_summary": "Side profile of laptop"}
    # Без preferred-товаров регион уходит в уточнение (товаров несколько, кодов нет).
    unresolved = match_region_to_products(region, [laptop, sneaker])
    assert unresolved.needs_clarification is True
    # С товарами своего image-документа — регион привязывается к ним без уточнения.
    resolved = match_region_to_products(region, [laptop, sneaker], preferred_product_ids=[laptop.id])
    assert resolved.needs_clarification is False
    assert resolved.product_ids == (laptop.id,)


def test_attach_segmented_collage_crops_attach_to_image_document_product(session: Session) -> None:
    """Кропы ракурсов коллажа привязываются к товару, распознанному из этого же изображения."""
    job = ProcessingJob(workflow_status="PROCESSING", processing_outcome="IN_PROGRESS")
    session.add(job)
    session.flush()
    doc = SourceDocument(
        processing_job_id=job.id,
        original_filename="notebook.png",
        declared_mime_type="image/png",
        detected_mime_type="image/png",
        content_sha256="b" * 64,
        storage_key="src/notebook.png",
    )
    session.add(doc)
    session.flush()
    laptop = Product(
        processing_job_id=job.id,
        entity_role="PRODUCT",
        title_raw="Silver laptop computer",
        source_metadata_raw={"origin_image_document_id": str(doc.id)},
    )
    other = Product(
        processing_job_id=job.id,
        entity_role="PRODUCT",
        title_raw="Electric standing desk",
        source_metadata_raw={},
    )
    session.add_all([laptop, other])
    session.flush()

    regions = {
        "notebook.png:image:0": [
            {"box_2d": [40, 40, 480, 480], "product_codes": [], "role": "main", "confidence": 0.95},
            {"box_2d": [500, 40, 960, 480], "product_codes": [], "role": "angle", "confidence": 0.9},
        ]
    }
    # Два разных товара на однотонном фоне: одинаковые после доводки до 3:4
    # кропы дедуплицировались бы по SHA и второй регион не привязался.
    # Тёмные прямоугольники дают достаточно «чернил», чтобы кроп не отсеялся
    # эвристикой looks_like_text_crop (как текст на белом листе).
    collage = Image.new("RGB", (600, 600), (255, 255, 255))
    collage.paste(Image.new("RGB", (260, 260), (30, 30, 30)), (40, 60))
    collage.paste(Image.new("RGB", (260, 260), (60, 60, 60)), (300, 300))
    collage_buf = BytesIO()
    collage.save(collage_buf, format="JPEG", quality=95)
    storage = _MemoryStorage()
    count = attach_embedded_images(
        session,
        Settings(_env_file=None),  # type: ignore[call-arg]
        document=doc,
        content=collage_buf.getvalue(),
        new_product_ids=[laptop.id],
        storage=storage,  # type: ignore[arg-type]
        vlm_image_regions=regions,
    )
    assert count == 2
    laptop_media = list(session.execute(select(ProductMedia).where(ProductMedia.product_id == laptop.id)).scalars())
    assert len(laptop_media) == 2
    assert all((row.metadata_json or {}).get("source") == "VLM_SEGMENTED_CROP" for row in laptop_media)
    # Ничего не ушло в уточнения и не привязалось к чужому товару.
    assert session.execute(select(UserClarification).where(UserClarification.processing_job_id == job.id)).all() == []
    assert session.execute(select(ProductMedia).where(ProductMedia.product_id == other.id)).scalars().all() == []


def _text_like_page(width: int = 400, height: int = 400) -> bytes:
    """Белый лист с редкими строками «текста» — как колонка подписей на каталоге."""
    img = Image.new("RGB", (width, height), (255, 255, 255))
    for y in range(10, height - 10, 14):
        for x in range(10, width - 10, 4):
            img.putpixel((x, y), (30, 30, 30))
    buf = BytesIO()
    img.save(buf, format="JPEG")
    return buf.getvalue()


def _photo_like(w: int = 400, h: int = 400) -> bytes:
    """Пёстрое «фото» с градиентом и шумом, без белых полей."""
    img = Image.new("RGB", (w, h))
    for y in range(h):
        for x in range(w):
            img.putpixel((x, y), ((x * 3) % 200 + 30, (y * 5) % 180 + 20, ((x + y) * 7) % 160 + 40))
    buf = BytesIO()
    img.save(buf, format="JPEG")
    return buf.getvalue()


def test_looks_like_text_crop_rejects_page_and_keeps_photo() -> None:
    """Текстовая колонка/коллаж отбрасывается, реальное фото остаётся."""
    assert looks_like_text_crop(_text_like_page()) is True
    assert looks_like_text_crop(_photo_like()) is False


def test_trim_text_margins_crops_blank_border_and_keeps_solid_image() -> None:
    """Пустые поля вокруг фото обрезаются; однотонная картинка не считается полем."""
    bordered = BytesIO()
    canvas = Image.new("RGB", (600, 600), (255, 255, 255))
    canvas.paste(Image.open(BytesIO(_photo_like(300, 300))), (150, 150))
    canvas.save(bordered, format="JPEG")
    trimmed = trim_text_margins(bordered.getvalue())
    assert trimmed is not None
    with Image.open(BytesIO(trimmed)) as result:
        assert result.width < 600 and result.height < 600
    # Однотонный квадрат не должен схлопываться в «поле».
    solid = _make_jpeg(400, 400, (200, 120, 80))
    assert trim_text_margins(solid) is None


def test_attach_segmented_regions_skips_text_only_crop(session: Session) -> None:
    """Регион VLM на текстовую колонку не попадает в media товара."""
    job = ProcessingJob(workflow_status="PROCESSING", processing_outcome="IN_PROGRESS")
    session.add(job)
    session.flush()
    doc = SourceDocument(
        processing_job_id=job.id,
        original_filename="page.jpg",
        declared_mime_type="image/jpeg",
        detected_mime_type="image/jpeg",
        content_sha256="c" * 64,
        storage_key="src/page.jpg",
    )
    product = Product(
        processing_job_id=job.id,
        entity_role="PRODUCT",
        source_product_code="SC-1",
        title_raw="SC-1 Sofa",
    )
    session.add_all([doc, product])
    session.flush()

    regions = {
        "page.jpg": [
            {"box_2d": [0, 0, 1000, 1000], "product_codes": ["SC-1"], "role": "main", "confidence": 0.95},
        ]
    }
    count = attach_embedded_images(
        session,
        Settings(_env_file=None),  # type: ignore[call-arg]
        document=doc,
        content=_text_like_page(600, 600),
        new_product_ids=[product.id],
        storage=_MemoryStorage(),  # type: ignore[arg-type]
        vlm_image_regions=regions,
    )
    assert count == 0
    assert session.execute(select(ProductMedia).where(ProductMedia.product_id == product.id)).all() == []


def test_looks_like_text_crop_keeps_dark_background_photo() -> None:
    """Фото на тёмном фоне (каталоги мебели/ванн) не считается текстовым кропом."""
    img = Image.new("RGB", (500, 500), (30, 30, 34))
    for y in range(80, 440):
        for x in range(90, 420):
            img.putpixel((x, y), (180, 140, 90))
    buf = BytesIO()
    img.save(buf, format="JPEG")
    assert looks_like_text_crop(buf.getvalue()) is False


def _jpeg_size(data: bytes) -> tuple[int, int]:
    with Image.open(BytesIO(data)) as img:
        return img.size


def test_pad_to_card_aspect_adds_background_to_wide_crop() -> None:
    """Широкий кроп на белом фоне дополняется до 3:4, товар не обрезается и не масштабируется."""
    img = Image.new("RGB", (600, 400), (255, 255, 255))
    img.paste(Image.new("RGB", (300, 200), (40, 40, 40)), (150, 100))
    buf = BytesIO()
    img.save(buf, format="JPEG", quality=95)
    padded = pad_to_card_aspect(buf.getvalue())
    assert padded is not None
    width, height = _jpeg_size(padded)
    assert abs(width / height - 0.75) < 0.02
    assert height == 800  # 600 * 4 / 3
    with Image.open(BytesIO(padded)) as result:
        # Товар остался целиком в центре, поля заполнены цветом фона.
        assert result.getpixel((5, 5)) == (255, 255, 255)
        center = result.getpixel((width // 2, height // 2))
        assert isinstance(center, tuple) and center[0] < 80


def test_pad_to_card_aspect_skips_non_uniform_or_already_3x4() -> None:
    """Сцена/коллаж и кроп, уже близкий к 3:4, не трогаются."""
    # Пестрое фото — фон не однотонный.
    assert pad_to_card_aspect(_photo_like(600, 400)) is None
    # Уже 3:4.
    img = Image.new("RGB", (300, 400), (255, 255, 255))
    img.paste(Image.new("RGB", (100, 100), (10, 10, 10)), (100, 150))
    buf = BytesIO()
    img.save(buf, format="JPEG")
    assert pad_to_card_aspect(buf.getvalue()) is None


def test_match_region_to_products_uses_same_page_products_without_codes() -> None:
    """PDF-каталог без кодов: регион относится к товарам своей страницы, а не ко всей задаче."""
    job_id = uuid4()
    page3_a = Product(id=uuid4(), processing_job_id=job_id, source_product_code="P0003", title_raw="Office desk walnut")
    page3_b = Product(id=uuid4(), processing_job_id=job_id, source_product_code="P0003", title_raw="Office desk white")
    page4 = Product(id=uuid4(), processing_job_id=job_id, source_product_code="P0004", title_raw="Office chair")
    region = {"confidence": 0.9, "role": "main", "visual_summary": "Office desk white"}
    # Регион с уникальным текстом привязывается к своему товару по visual_summary.
    resolved = match_region_to_products(region, [page3_a, page3_b, page4], page_product_ids=[page3_a.id, page3_b.id])
    assert resolved.needs_clarification is False
    assert resolved.product_ids == (page3_b.id,)
    # Непонятный текст при нескольких товарах страницы уходит в уточнение, а не ко всем сразу.
    vague = {"confidence": 0.9, "role": "main", "visual_summary": "Some product photo"}
    unresolved = match_region_to_products(vague, [page3_a, page3_b, page4], page_product_ids=[page3_a.id, page3_b.id])
    assert unresolved.needs_clarification is True
    assert unresolved.product_ids == ()


def test_media_clarification_options_scoped_to_page_and_capped(session: Session) -> None:
    """Фото PDF с кодом своей страницы привязывается к товарам страницы, а не уходит в уточнение по всей задаче."""
    import pymupdf

    job = ProcessingJob(workflow_status="PROCESSING", processing_outcome="IN_PROGRESS")
    session.add(job)
    session.flush()
    doc = SourceDocument(
        processing_job_id=job.id,
        original_filename="catalog.pdf",
        declared_mime_type="application/pdf",
        detected_mime_type="application/pdf",
        content_sha256="d" * 64,
        storage_key="src/catalog.pdf",
    )
    page2_products = [
        Product(
            processing_job_id=job.id,
            entity_role="PRODUCT",
            source_product_code="P0002",
            title_raw=("Spotlight lamp" if index == 0 else "Spiral CFL bulb"),
        )
        for index in range(2)
    ]
    page3_products = [
        Product(
            processing_job_id=job.id,
            entity_role="PRODUCT",
            source_product_code="P0003",
            title_raw=f"Page3 item {index}",
        )
        for index in range(3)
    ]
    other_products = [
        Product(
            processing_job_id=job.id,
            entity_role="PRODUCT",
            source_product_code=f"X{index:03d}",
            title_raw=f"Other item {index}",
        )
        for index in range(15)
    ]
    session.add_all([doc, *page2_products, *page3_products, *other_products])
    session.flush()

    pdf = pymupdf.open()
    for _ in range(2):
        page = pdf.new_page(width=300, height=400)
        page.insert_image(pymupdf.Rect(0, 0, 300, 400), stream=_make_jpeg(300, 400))
    content = pdf.tobytes()
    pdf.close()

    regions = {
        "catalog.pdf:page=2": [
            {
                "box_2d": [100, 100, 800, 800],
                "product_codes": [],
                "role": "main",
                "confidence": 0.95,
                "visual_summary": "Spiral CFL bulb",
            }
        ]
    }
    settings = Settings(_env_file=None)  # type: ignore[call-arg]
    count = attach_embedded_images(
        session,
        settings,
        document=doc,
        content=content,
        new_product_ids=[item.id for item in page2_products],
        storage=_MemoryStorage(),  # type: ignore[arg-type]
        vlm_image_regions=regions,
    )
    # Регион привязался к своему товару страницы (1 медиа), а не ко всем товарам страницы.
    assert count == 1
    assert session.execute(select(UserClarification).where(UserClarification.processing_job_id == job.id)).all() == []
    attached = session.execute(select(ProductMedia).where(ProductMedia.processing_job_id == job.id)).scalars().all()
    assert {row.product_id for row in attached} == {page2_products[1].id}


def test_media_clarification_options_never_exceed_cap(session: Session) -> None:
    """Когда контекста страницы нет, список вариантов ограничен верхним пределом."""
    job = ProcessingJob(workflow_status="PROCESSING", processing_outcome="IN_PROGRESS")
    session.add(job)
    session.flush()
    doc = SourceDocument(
        processing_job_id=job.id,
        original_filename="catalog.jpg",
        declared_mime_type="image/jpeg",
        detected_mime_type="image/jpeg",
        content_sha256="e" * 64,
        storage_key="src/catalog.jpg",
    )
    products = [
        Product(
            processing_job_id=job.id,
            entity_role="PRODUCT",
            source_product_code=None,
            title_raw=f"Product {index}",
        )
        for index in range(20)
    ]
    session.add_all([doc, *products])
    session.flush()

    regions = {
        "catalog.jpg": [{"box_2d": [100, 100, 800, 800], "product_codes": [], "role": "detail", "confidence": 0.4}]
    }
    count = attach_embedded_images(
        session,
        Settings(_env_file=None),  # type: ignore[call-arg]
        document=doc,
        content=_make_jpeg(600, 600),
        new_product_ids=[item.id for item in products],
        storage=_MemoryStorage(),  # type: ignore[arg-type]
        vlm_image_regions=regions,
    )
    assert count == 1
    clar = session.execute(select(UserClarification).where(UserClarification.processing_job_id == job.id)).scalar_one()
    product_options = [opt for opt in clar.answer_options if opt.get("product_id")]
    assert len(product_options) <= 12
    assert any(opt.get("action") == "skip" for opt in clar.answer_options)


def test_media_clarification_options_scoped_by_vlm_source_page(session: Session) -> None:
    """VLM-строки несут страницу PDF: регион без кодов привязывается к товарам своей страницы."""
    import pymupdf

    job = ProcessingJob(workflow_status="PROCESSING", processing_outcome="IN_PROGRESS")
    session.add(job)
    session.flush()
    doc = SourceDocument(
        processing_job_id=job.id,
        original_filename="catalog.pdf",
        declared_mime_type="application/pdf",
        detected_mime_type="application/pdf",
        content_sha256="f" * 64,
        storage_key="src/catalog.pdf",
    )
    page2_products = [
        Product(
            processing_job_id=job.id,
            entity_role="PRODUCT",
            title_raw=("Spotlight lamp" if index == 0 else "Spiral CFL bulb" if index == 1 else "LED tube lamp"),
            source_metadata_raw={"row_indexes": [index], "source_pages": [2]},
        )
        for index in range(3)
    ]
    page3_products = [
        Product(
            processing_job_id=job.id,
            entity_role="PRODUCT",
            title_raw=f"Page3 lamp {index}",
            source_metadata_raw={"row_indexes": [10 + index], "source_pages": [3]},
        )
        for index in range(2)
    ]
    session.add_all([doc, *page2_products, *page3_products])
    session.flush()

    pdf = pymupdf.open()
    for _ in range(3):
        page = pdf.new_page(width=300, height=400)
        page.insert_image(pymupdf.Rect(0, 0, 300, 400), stream=_make_jpeg(300, 400))
    content = pdf.tobytes()
    pdf.close()

    regions = {
        "catalog.pdf:page=2": [
            {
                "box_2d": [100, 100, 800, 800],
                "product_codes": [],
                "role": "main",
                "confidence": 0.95,
                "visual_summary": "LED tube lamp",
            }
        ]
    }
    count = attach_embedded_images(
        session,
        Settings(_env_file=None),  # type: ignore[call-arg]
        document=doc,
        content=content,
        new_product_ids=[item.id for item in page2_products],
        storage=_MemoryStorage(),  # type: ignore[arg-type]
        vlm_image_regions=regions,
    )
    # Регион без кодов привязан к конкретному товару своей страницы по visual_summary.
    assert count == 1
    assert session.execute(select(UserClarification).where(UserClarification.processing_job_id == job.id)).all() == []
    attached = session.execute(select(ProductMedia).where(ProductMedia.processing_job_id == job.id)).scalars().all()
    assert {row.product_id for row in attached} == {page2_products[2].id}


def test_region_matches_specific_product_by_visual_summary_not_whole_page() -> None:
    """visual_summary региона сопоставляется с конкретным товаром страницы, а не со всеми сразу."""
    job_id = uuid4()
    spotlight = Product(id=uuid4(), processing_job_id=job_id, title_raw="LED spotlight lamp on white background")
    tube = Product(id=uuid4(), processing_job_id=job_id, title_raw="LED tube lamp on white background")
    spiral = Product(id=uuid4(), processing_job_id=job_id, title_raw="Spiral CFL lamp on green background")
    page_ids = [spotlight.id, tube.id, spiral.id]
    region = {"confidence": 0.9, "visual_summary": "LED tube lamp on white background"}
    result = match_region_to_products(region, [spotlight, tube, spiral], page_product_ids=page_ids)
    assert result.needs_clarification is False
    assert result.product_ids == (tube.id,)
    # Дублирующийся title: неоднозначно → уточнение, а не привязка ко всей странице.
    twin = Product(id=uuid4(), processing_job_id=job_id, title_raw="LED tube lamp on white background")
    ambiguous = match_region_to_products(region, [spotlight, tube, twin], page_product_ids=page_ids)
    assert ambiguous.needs_clarification is True
    assert ambiguous.product_ids == ()


def test_region_page_scope_only_autolinks_single_product_page() -> None:
    """Без совпадения по тексту/кодам регион сам привязывается только когда товар страницы один."""
    job_id = uuid4()
    only = Product(id=uuid4(), processing_job_id=job_id, title_raw="Unique lamp")
    region = {"confidence": 0.9, "visual_summary": "Something completely unrelated"}
    single = match_region_to_products(region, [only], page_product_ids=[only.id])
    assert single.needs_clarification is False
    assert single.product_ids == (only.id,)
    another = Product(id=uuid4(), processing_job_id=job_id, title_raw="Another lamp")
    many = match_region_to_products(region, [only, another], page_product_ids=[only.id, another.id])
    assert many.needs_clarification is True
    assert many.product_ids == ()
