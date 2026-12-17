"""Извлечение встроенных фотографий каталогов в галереи товаров."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from hashlib import sha256
import re
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.domain.media import ImageMetadataError, extract_image_metadata
from app.errors import AppError
from app.models import Product, ProductMedia, ProductVariant, SourceDocument
from app.parsers.limits import limits_from_settings
from app.parsers.zip_guard import open_safe_zip
from app.providers.vlm import iter_pdf_pages_jpeg
from app.services.clarification import create_clarification
from app.services.job_pipeline.image_segmentation import (
    crop_image_region,
    crop_is_card_ready,
    looks_like_text_crop,
    match_region_to_products,
    pad_to_card_aspect,
    trim_text_margins,
)
from app.services.job_pipeline.media_gallery import suppress_pipeline_archive_media
from app.services.mime_sniff import sniff_format
from app.services.s3 import S3StorageService

_PAGE_LOCATOR_RE = re.compile(r"page=(\d+)")
# Сколько товаров показывать кнопками в уточнении по картинке (плюс «пропустить»).
_MAX_MEDIA_OPTIONS = 12


@dataclass(frozen=True, slots=True)
class EmbeddedImage:
    """Исходное изображение с номером страницы или слайда, если он известен."""

    data: bytes
    locator: str
    page_number: int | None


def iter_embedded_images(content: bytes, mime_type: str, settings: Settings) -> Iterator[EmbeddedImage]:
    """Потоково выдаёт картинки PDF, DOCX и PPTX с лимитом количества."""
    if mime_type == "application/pdf":
        import pymupdf

        with pymupdf.open(stream=content, filetype="pdf") as pdf:
            count = 0
            for page_index in range(min(pdf.page_count, settings.max_pdf_pages)):
                for image_index, image_info in enumerate(pdf[page_index].get_images(full=True)):
                    if count >= 200:
                        return
                    xref = int(image_info[0])
                    data = pdf.extract_image(xref).get("image", b"")
                    if data:
                        yield EmbeddedImage(data, f"page={page_index + 1}:image={image_index}", page_index + 1)
                        count += 1
    elif mime_type in {
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    }:
        prefix = "word/media/" if "wordprocessingml" in mime_type else "ppt/media/"
        with open_safe_zip(content, limits_from_settings(settings)) as archive:
            for name in sorted(name for name in archive.namelist() if name.startswith(prefix))[:200]:
                yield EmbeddedImage(archive.read(name), name, None)


def _extract_page_number(locator: str) -> int | None:
    match = _PAGE_LOCATOR_RE.search(locator)
    return int(match.group(1)) if match else None


def _load_variants_by_product(session: Session, product_ids: list[UUID]) -> dict[UUID, list[ProductVariant]]:
    """Загружает варианты товаров одним запросом и группирует по product_id."""
    variants_by_product: dict[UUID, list[ProductVariant]] = {}
    for variant in session.execute(select(ProductVariant).where(ProductVariant.product_id.in_(product_ids))).scalars():
        variants_by_product.setdefault(variant.product_id, []).append(variant)
    return variants_by_product


def _render_needed_pdf_pages(
    content: bytes, mime_type: str, vlm_image_regions: dict[str, list[dict[str, Any]]]
) -> dict[int, bytes]:
    """Рендерит в JPEG только те PDF-страницы, для которых есть VLM-регионы."""
    page_bytes_map: dict[int, bytes] = {}
    if mime_type != "application/pdf":
        return page_bytes_map
    needed_pages = sorted(
        {
            page_no
            for locator, regions in vlm_image_regions.items()
            if regions and (page_no := _extract_page_number(locator)) is not None
        }
    )
    if not needed_pages:
        return page_bytes_map
    for page_no, rendered in iter_pdf_pages_jpeg(content, page_numbers=needed_pages):
        if rendered:
            page_bytes_map[page_no] = rendered
    return page_bytes_map


def _attach_segmented_regions(
    session: Session,
    settings: Settings,
    *,
    document: SourceDocument,
    content: bytes,
    mime_type: str,
    vlm_image_regions: dict[str, list[dict[str, Any]]],
    storage_service: S3StorageService,
) -> int:
    """Вырезает регионы VLM (`box_2d`) и привязывает их ко всем товарам задачи."""
    all_products = list(
        session.execute(select(Product).where(Product.processing_job_id == document.processing_job_id)).scalars()
    )
    if not all_products:
        return 0

    variants_by_product = _load_variants_by_product(session, [p.id for p in all_products])

    # Image-документ (коллаж ракурсов): товары, распознанные из этого же файла,
    # получают его кропы, даже если в задаче есть другие товары без кодов.
    doc_product_ids: list[UUID] | None = None
    if not mime_type.startswith("application/pdf"):
        doc_id_str = str(document.id)
        doc_product_ids = [
            product.id
            for product in all_products
            if str((product.source_metadata_raw or {}).get("origin_image_document_id") or "") == doc_id_str
        ] or None

    page_bytes_map = _render_needed_pdf_pages(content, mime_type, vlm_image_regions)
    page_products = _pdf_page_products(all_products) if mime_type.startswith("application/pdf") else {}

    count = 0
    for locator, regions in vlm_image_regions.items():
        if not regions:
            continue
        source_bytes = _region_source_bytes(locator, mime_type, content, page_bytes_map)
        if not source_bytes:
            continue
        page_no = _extract_page_number(locator)
        page_product_ids = page_products.get(page_no) if page_no is not None else None

        for region_idx, region in enumerate(regions):
            stored = _store_segmented_region(
                region,
                region_idx=region_idx,
                locator=locator,
                source_bytes=source_bytes,
                document=document,
                settings=settings,
                storage_service=storage_service,
            )
            if stored is None:
                continue
            media_args, role = stored
            match_result = match_region_to_products(
                region,
                all_products,
                variants_by_product,
                preferred_product_ids=doc_product_ids,
                page_product_ids=page_product_ids,
            )
            if not match_result.needs_clarification and match_result.product_ids:
                count += _attach_media_to_products(session, media_args, match_result)
            elif _create_ambiguous_media(
                session, media_args, region, page_product_options(all_products, page_product_ids)
            ):
                count += 1
    return count


def _pdf_page_products(products: list[Product]) -> dict[int, list[UUID]]:
    """Страница PDF -> товары, распознанные с этой страницы.

    Страницу дают метаданные товара (`source_metadata_raw.source_pages`, проставлены
    из VLM-строк) или синтетический код страницы `P0002` / `P0003`… (`synthetic_rows_from_pages`).
    Без этого контекста регион без кодов уходит в уточнение по всем товарам задачи.
    """
    by_page: dict[int, list[UUID]] = {}
    for product in products:
        pages = _product_source_pages(product)
        code = (product.source_product_code or "").strip().upper()
        if len(code) >= 2 and code[0] == "P" and code[1:].isdigit():
            pages.add(int(code[1:]))
        for page_no in sorted(pages):
            bucket = by_page.setdefault(page_no, [])
            if product.id not in bucket:
                bucket.append(product.id)
    return by_page


def _product_source_pages(product: Product) -> set[int]:
    """Номера страниц PDF из метаданных товара (`source_pages`)."""
    meta = product.source_metadata_raw if isinstance(product.source_metadata_raw, dict) else {}
    pages: set[int] = set()
    for raw in meta.get("source_pages") or []:
        try:
            pages.add(int(raw))
        except TypeError, ValueError:
            continue
    return pages


def page_product_options(products: list[Product], page_product_ids: list[UUID] | None) -> list[Product]:
    """Товары-кандидаты для вариантов ответа: товары своей страницы, иначе все товары задачи."""
    if not page_product_ids:
        return products
    wanted = set(page_product_ids)
    scoped = [item for item in products if item.id in wanted]
    return scoped or products


def _region_source_bytes(
    locator: str, mime_type: str, content: bytes, page_bytes_map: dict[int, bytes]
) -> bytes | None:
    """Исходные байты для локатора: страница PDF или весь контент документа."""
    if mime_type != "application/pdf":
        return content
    page_no = _extract_page_number(locator)
    return page_bytes_map.get(page_no) if page_no is not None else None


def _store_segmented_region(
    region: dict[str, Any],
    *,
    region_idx: int,
    locator: str,
    source_bytes: bytes,
    document: SourceDocument,
    settings: Settings,
    storage_service: S3StorageService,
) -> tuple[_MediaSpec, str] | None:
    """Обрезает регион, кладёт его в S3 и готовит `_MediaSpec`; None — регион пропускается."""
    role = str(region.get("role") or "main").strip().lower()
    if role == "noise":
        return None
    box_2d = region.get("box_2d")
    if not isinstance(box_2d, list):
        return None
    cropped = crop_image_region(source_bytes, box_2d)
    if cropped is None:
        return None
    # Коллаж: VLM может захватить поля/подписи рядом с фото — ужимаем до фото.
    # На студийном (однотонном) фоне поля — часть композиции карточки 3:4:
    # обрезав их плотно по товару, получаем «определённый» фон с торцами
    # по краю, поэтому такой кроп не ужимаем.
    if not crop_is_card_ready(cropped):
        trimmed = trim_text_margins(cropped)
        if trimmed is not None:
            cropped = trimmed
    # VLM иногда кадрирует текстовую колонку/коллаж вместо фото — такой кроп
    # нельзя ставить в галерею, даже если промпт просил отделить текст.
    if looks_like_text_crop(cropped):
        return None
    # Карточка показывает фото в портрете 3:4: кроп на однотонном фоне
    # доводим до 3:4, чтобы товар не упирался в края зоны.
    padded = pad_to_card_aspect(cropped)
    if padded is not None:
        cropped = padded
    try:
        fmt, image_mime = sniff_format(cropped, None)
        meta = extract_image_metadata(cropped)
    except AppError, ImageMetadataError, ValueError:
        return None
    digest = sha256(cropped).hexdigest()
    key = f"media/{document.processing_job_id}/{document.id}/segmented/{digest}.{fmt.lower()}"
    storage_service.put_object_bytes(
        bucket=settings.s3_storage_bucket,
        key=key,
        data=cropped,
        content_type=image_mime,
    )
    base_meta: dict[str, Any] = {
        "source": "VLM_SEGMENTED_CROP",
        "locator": f"{locator}:region={region_idx}",
        "role": role,
        "box_2d": box_2d,
        "confidence": region.get("confidence", 0.5),
    }
    if region.get("visual_summary"):
        base_meta["visual_summary"] = region["visual_summary"]
    if region.get("variant_hint"):
        base_meta["variant_hint"] = region["variant_hint"]
    spec = _MediaSpec(
        document_id=document.id,
        processing_job_id=document.processing_job_id,
        key=key,
        digest=digest,
        mime_type=image_mime,
        meta=meta,
        base_meta=base_meta,
    )
    return spec, role


@dataclass(slots=True)
class _MediaSpec:
    """Параметры создаваемой записи ProductMedia (общие для всех веток)."""

    document_id: UUID
    processing_job_id: UUID
    key: str
    digest: str
    mime_type: str
    meta: dict[str, Any]
    base_meta: dict[str, Any]


def _attach_media_to_products(session: Session, spec: _MediaSpec, match_result: Any) -> int:
    """Создаёт ProductMedia для каждого сопоставленного товара; возвращает число новых."""
    created = 0
    for prod_id in match_result.product_ids:
        existing = session.execute(
            select(ProductMedia.id).where(
                ProductMedia.source_document_id == spec.document_id,
                ProductMedia.content_sha256 == spec.digest,
                ProductMedia.product_id == prod_id,
            )
        ).first()
        if existing is not None:
            continue
        session.add(
            ProductMedia(
                processing_job_id=spec.processing_job_id,
                product_id=prod_id,
                variant_id=match_result.variant_ids.get(prod_id),
                source_document_id=spec.document_id,
                storage_key=spec.key,
                content_sha256=spec.digest,
                mime_type=spec.mime_type,
                width=int(spec.meta["width"]),
                height=int(spec.meta["height"]),
                metadata_json=dict(spec.base_meta),
            )
        )
        created += 1
    session.flush()
    return created


def _create_ambiguous_media(
    session: Session, spec: _MediaSpec, region: dict[str, Any], all_products: list[Product]
) -> bool:
    """Создаёт непривязанную ProductMedia и уточнение пользователю; False, если уже была.

    `all_products` — товары-кандидаты в вариантах ответа (для PDF — товары своей
    страницы, если они известны), чтобы список вариантов не разрастался до всей задачи.
    """
    existing = session.execute(
        select(ProductMedia.id).where(
            ProductMedia.source_document_id == spec.document_id,
            ProductMedia.content_sha256 == spec.digest,
            ProductMedia.product_id.is_(None),
        )
    ).first()
    if existing is not None:
        return False
    media = ProductMedia(
        processing_job_id=spec.processing_job_id,
        product_id=None,
        source_document_id=spec.document_id,
        storage_key=spec.key,
        content_sha256=spec.digest,
        mime_type=spec.mime_type,
        width=int(spec.meta["width"]),
        height=int(spec.meta["height"]),
        metadata_json=dict(spec.base_meta),
    )
    session.add(media)
    session.flush()
    summary = str(region.get("visual_summary") or "").strip()
    question_text = (
        f"К какому товару относится это изображение ({summary})?"
        if summary
        else "К какому товару относится это изображение из каталога?"
    )
    options: list[dict[str, str]] = [
        {"product_id": str(item.id), "label": item.title_raw or item.source_product_code or str(item.id)}
        for item in all_products[:_MAX_MEDIA_OPTIONS]
    ]
    options.append({"action": "skip", "label": "Не товар / пропустить"})
    create_clarification(
        session,
        processing_job_id=spec.processing_job_id,
        question_id=f"media-assign:{media.id}",
        scope_type="media",
        scope_entity_ids=[str(media.id)],
        target_field="media",
        reason="AMBIGUOUS_MEDIA_ASSOCIATION",
        question_text=question_text,
        question_params={"summary": summary} if summary else {},
        is_blocking=False,
        answer_options=options,
    )
    return True


def attach_embedded_images(
    session: Session,
    settings: Settings,
    *,
    document: SourceDocument,
    content: bytes | None,
    new_product_ids: list[UUID],
    storage: S3StorageService | None = None,
    vlm_image_regions: dict[str, list[dict[str, Any]]] | None = None,
) -> int:
    """Сохраняет картинки и связывает их с товарами (через VLM-сегментацию или fallback)."""
    mime_type = document.detected_mime_type or document.declared_mime_type or ""
    if content is None:
        return 0
    storage_service = storage or S3StorageService(settings)
    if vlm_image_regions and any(vlm_image_regions.values()):
        segmented_count = _attach_segmented_regions(
            session,
            settings,
            document=document,
            content=content,
            mime_type=mime_type,
            vlm_image_regions=vlm_image_regions,
            storage_service=storage_service,
        )
        if segmented_count > 0:
            # Quarantine SOURCE_DOCUMENT — служебный архив, не второе товарное фото.
            suppress_pipeline_archive_media(
                session,
                document_id=document.id,
                product_ids=new_product_ids or None,
            )
            session.flush()
            return segmented_count
    if mime_type not in {
        "application/pdf",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    }:
        return 0
    products = list(
        session.execute(
            select(Product).where(
                Product.processing_job_id == document.processing_job_id,
                Product.id.in_(new_product_ids),
            )
        ).scalars()
    )
    if not products:
        return 0
    by_page = {
        int(product.source_product_code[1:]): product
        for product in products
        if product.source_product_code
        and product.source_product_code.startswith("P")
        and product.source_product_code[1:].isdigit()
    }
    count = sum(
        1
        for image in iter_embedded_images(content, mime_type, settings)
        if _store_embedded_image(
            session,
            settings,
            document=document,
            image=image,
            by_page=by_page,
            products=products,
            storage_service=storage_service,
        )
    )
    return count


def _store_embedded_image(
    session: Session,
    settings: Settings,
    *,
    document: SourceDocument,
    image: Any,
    by_page: dict[int, Product],
    products: list[Product],
    storage_service: S3StorageService,
) -> bool:
    """Сохраняет одно встроенное изображение и привязывает его к товару.

    Возвращает True, если создана новая запись ProductMedia.
    """
    if len(image.data) > settings.max_file_size_mib * 1024 * 1024:
        return False
    try:
        fmt, image_mime = sniff_format(image.data, None)
        if fmt not in {"JPEG", "PNG", "WEBP", "TIFF"}:
            return False
        meta = extract_image_metadata(image.data)
    except AppError, ImageMetadataError, ValueError:
        return False
    digest = sha256(image.data).hexdigest()
    product = by_page.get(image.page_number) if image.page_number is not None else None
    if product is None and len(products) == 1:
        product = products[0]
    existing = session.execute(
        select(ProductMedia.id).where(
            ProductMedia.source_document_id == document.id,
            ProductMedia.content_sha256 == digest,
            ProductMedia.product_id == (product.id if product else None),
        )
    ).first()
    if existing is not None:
        return False
    key = f"media/{document.processing_job_id}/{document.id}/embedded/{digest}.{fmt.lower()}"
    storage_service.put_object_bytes(
        bucket=settings.s3_storage_bucket,
        key=key,
        data=image.data,
        content_type=image_mime,
    )
    media = ProductMedia(
        processing_job_id=document.processing_job_id,
        product_id=product.id if product else None,
        source_document_id=document.id,
        storage_key=key,
        content_sha256=digest,
        mime_type=image_mime,
        width=int(meta["width"]),
        height=int(meta["height"]),
        metadata_json={"source": "EMBEDDED_IMAGE", "locator": image.locator, "role": "product"},
    )
    session.add(media)
    session.flush()
    if product is None:
        create_clarification(
            session,
            processing_job_id=document.processing_job_id,
            question_id=f"media-assign:{media.id}",
            scope_type="media",
            scope_entity_ids=[str(media.id)],
            target_field="media",
            reason="AMBIGUOUS_MEDIA_ASSOCIATION",
            question_text="К какому товару относится это изображение из каталога?",
            question_params={},
            is_blocking=False,
            answer_options=[
                {"product_id": str(item.id), "label": item.title_raw or item.source_product_code or str(item.id)}
                for item in products
            ],
        )
    return True
