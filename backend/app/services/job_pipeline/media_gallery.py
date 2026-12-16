"""Правила видимости media в галерее карточки.

Один загруженный файл не должен превращаться в несколько «товарных» фото из‑за
служебных копий пайплайна (quarantine SOURCE_DOCUMENT, производные кропы и т.п.).
"""

from __future__ import annotations

from collections import defaultdict
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import ProductMedia

# Служебный снимок исходного файла (часто quarantine) — не отдельное товарное фото,
# если по тому же document уже есть производный кадр для галереи.
_PIPELINE_ARCHIVE_SOURCES = frozenset({"SOURCE_DOCUMENT"})


def media_source(row: ProductMedia) -> str:
    """Код происхождения media из metadata_json."""
    meta = row.metadata_json if isinstance(row.metadata_json, dict) else {}
    return str(meta.get("source") or "").strip().upper()


def is_pipeline_archive_media(row: ProductMedia) -> bool:
    """True для служебного архива исходника (quarantine / SOURCE_DOCUMENT)."""
    if media_source(row) in _PIPELINE_ARCHIVE_SOURCES:
        return True
    key = (row.storage_key or "").lstrip("/")
    return key.startswith("quarantine/")


def gallery_visible_media(rows: list[ProductMedia]) -> list[ProductMedia]:
    """Оставляет кадры для галереи: без дубля архива, если есть производные с того же файла.

    - Разные `source_document_id` → разные фото (как и должно быть).
    - Несколько VLM-регионов одного документа → все остаются (разные ракурсы/позиции).
    - SOURCE_DOCUMENT / quarantine рядом с кропом того же документа → архив скрыт.
    - Если производных нет — показываем исходник (единственное реальное фото).
    """
    if not rows:
        return []

    by_document: dict[UUID | None, list[ProductMedia]] = defaultdict(list)
    for row in rows:
        by_document[row.source_document_id].append(row)

    visible: list[ProductMedia] = []
    for document_id, group in by_document.items():
        if document_id is None:
            visible.extend(group)
            continue
        derived = [row for row in group if not is_pipeline_archive_media(row)]
        if derived:
            visible.extend(derived)
        else:
            visible.extend(group)

    # None нельзя сравнивать с datetime; равные ключи оставляем в исходном порядке (stable).
    visible.sort(key=lambda row: (row.created_at is None, row.created_at))
    return visible


def suppress_pipeline_archive_media(
    session: Session,
    *,
    document_id: UUID,
    product_ids: list[UUID] | None = None,
) -> int:
    """Помечает quarantine SOURCE_DOCUMENT как служебный дубль, если есть производные кадры.

    Не удаляет строки (provenance / «скачать оригинал»), но убирает их из выбора
    primary и помечает `is_exact_duplicate` + `gallery_hidden`.
    """
    stmt = select(ProductMedia).where(ProductMedia.source_document_id == document_id)
    if product_ids:
        stmt = stmt.where(ProductMedia.product_id.in_(product_ids))
    media_rows = list(session.execute(stmt).scalars())
    if not media_rows:
        return 0

    by_product: dict[UUID | None, list[ProductMedia]] = defaultdict(list)
    for row in media_rows:
        by_product[row.product_id].append(row)

    suppressed = 0
    for group in by_product.values():
        derived = [row for row in group if not is_pipeline_archive_media(row)]
        if not derived:
            continue
        preferred = derived[0]
        for row in group:
            if not is_pipeline_archive_media(row):
                continue
            meta = dict(row.metadata_json or {})
            already = (
                row.is_exact_duplicate
                and row.derived_from_media_id == preferred.id
                and bool(meta.get("gallery_hidden"))
            )
            if already:
                continue
            row.is_exact_duplicate = True
            row.derived_from_media_id = preferred.id
            meta["gallery_hidden"] = True
            meta["gallery_hide_reason"] = "pipeline_archive_superseded_by_derived"
            row.metadata_json = meta
            suppressed += 1
    if suppressed:
        session.flush()
    return suppressed
