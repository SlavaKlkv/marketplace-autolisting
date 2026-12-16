"""Маппинг исходных документов карточки для API."""

from __future__ import annotations

from pathlib import Path
import re
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.cards.schemas import CardSourceLocationOut, CardSourceOut
from app.models import DocumentPage, FieldEvidence, ProductCard, SourceDocument

_PAGE_LOCATOR_RE = re.compile(r"(?:page|slide)\s*[=:#]\s*(\d+)", re.IGNORECASE)
_SHEET_LOCATOR_RE = re.compile(r"sheet\s*[=:]\s*([^!;,\]]+)", re.IGNORECASE)
_PREVIEWABLE_FORMATS: frozenset[str] = frozenset(
    {
        "PDF",
        "JPEG",
        "JPG",
        "PNG",
        "WEBP",
        "TIFF",
        "GIF",
        "CSV",
        "TSV",
        "XLSX",
        "XLS",
        "TXT",
        "JSON",
        "XML",
        "MD",
        "DOCX",
        "PPTX",
    }
)
_PREVIEWABLE_MIME_TYPES: frozenset[str] = frozenset(
    {
        "application/pdf",
        "application/json",
        "application/xml",
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "application/vnd.ms-excel",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    }
)
_ROUTE_PRIORITY: dict[str, int] = {
    "LLM_ESCALATED": 0,
    "LLM": 1,
    "OCR_LAYOUT": 2,
    "DETERMINISTIC": 3,
}


def _basename_only(filename: str) -> str:
    """Возвращает имя файла без каталогов (поддерживает POSIX и Windows пути)."""
    normalized = filename.replace("\\", "/").strip()
    return Path(normalized).name if normalized else filename


def _is_previewable_document(doc: SourceDocument, pages: list[DocumentPage]) -> bool:
    """Определяет, можно ли показать документ или его страницы в модальном окне."""
    if any(page.rendered_storage_key for page in pages):
        return True
    fmt = (doc.source_format or "").upper()
    if fmt in _PREVIEWABLE_FORMATS:
        return True
    mime = (doc.detected_mime_type or doc.declared_mime_type or "").lower()
    return mime.startswith("image/") or mime.startswith("text/") or mime in _PREVIEWABLE_MIME_TYPES


def _parse_location(locator: str) -> tuple[int | None, str | None]:
    """Извлекает номер страницы/слайда и имя листа из строки source_locator."""
    page_match = _PAGE_LOCATOR_RE.search(locator)
    page_number = int(page_match.group(1)) if page_match else None
    sheet_match = _SHEET_LOCATOR_RE.search(locator)
    sheet_name = sheet_match.group(1).strip() if sheet_match else None
    return page_number, sheet_name


def _normalize_source_value(value: object) -> str:
    """Нормализует значение поля карточки/evidence для сопоставления источников."""
    if value is None:
        return ""
    return " ".join(str(value).replace("\u00a0", " ").split()).casefold()


def _card_fact_values(card: ProductCard) -> set[str]:
    """Значения полей карточки (facts + fields), по которым ищем «свои» evidence."""
    payload = card.payload if isinstance(card.payload, dict) else {}
    values: set[str] = set()
    for section in ("facts", "fields"):
        raw = payload.get(section)
        if not isinstance(raw, dict):
            continue
        for value in raw.values():
            if isinstance(value, (str, int, float)) and not isinstance(value, bool):
                normalized = _normalize_source_value(value)
                if normalized:
                    values.add(normalized)
    return values


def _docs_by_card_values(
    docs: list[SourceDocument],
    card: ProductCard,
    pages_by_doc: dict[UUID, list[DocumentPage]],
    job_evidence: list[FieldEvidence] | None = None,
) -> list[SourceDocument]:
    """Документы, чьи evidence совпадают со значениями полей карточки.

    Fallback для legacy-карточек без `linked_entity_id`: распределение по карточкам
    по фактическим значениям (title/price/SKU/описание и т.д.).
    """
    values = _card_fact_values(card)
    if not values:
        return []
    if job_evidence is None:
        return []
    matched_doc_ids: set[UUID] = set()
    for evidence in job_evidence:
        if evidence.source_document_id is None:
            continue
        candidates = (
            _normalize_source_value(evidence.normalized_candidate),
            _normalize_source_value(evidence.raw_value),
        )
        if any(candidate and candidate in values for candidate in candidates):
            matched_doc_ids.add(evidence.source_document_id)
    return [doc for doc in docs if doc.id in matched_doc_ids]


def _fallback_docs_for_card(
    docs: list[SourceDocument],
    card: ProductCard,
    pages_by_doc: dict[UUID, list[DocumentPage]],
    job_evidence: list[FieldEvidence] | None = None,
) -> list[SourceDocument]:
    """Выбирает документы карточки для старых записей без привязанных evidence."""
    payload = card.payload if isinstance(card.payload, dict) else {}
    meta = card.source_metadata_raw if isinstance(card.source_metadata_raw, dict) else {}
    origin_id = meta.get("origin_image_document_id") or payload.get("origin_image_document_id")
    if origin_id:
        try:
            return [doc for doc in docs if doc.id == UUID(str(origin_id))]
        except ValueError:
            pass

    locator = str(meta.get("source_locator") or payload.get("source_locator") or "")
    if locator:
        for doc in docs:
            if any(locator in (page.source_locator or "") for page in pages_by_doc.get(doc.id, [])):
                return [doc]

    # Несколько файлов в задаче: распределяем документы по карточкам по совпадению
    # значений полей с evidence — иначе все карточки показали бы все файлы задачи.
    matched = _docs_by_card_values(docs, card, pages_by_doc, job_evidence)
    if matched:
        return matched

    # Один документ в задаче — он и есть источник карточки.
    return [docs[0]] if len(docs) == 1 else []


def _load_card_evidence(
    session: Session, card: ProductCard, doc_ids: list[UUID]
) -> tuple[list[FieldEvidence], dict[UUID, list[FieldEvidence]], Any]:
    """Evidence карточки по entity, группировка по документу и SQL-запрос всего evidence задачи."""
    entity_ids = [eid for eid in (card.product_id, card.variant_id) if eid is not None]
    evidence_stmt = select(FieldEvidence).where(
        FieldEvidence.processing_job_id == card.processing_job_id,
        FieldEvidence.source_document_id.in_(doc_ids),
    )
    scoped_evidence: list[FieldEvidence] = []
    if entity_ids:
        scoped_evidence = list(
            session.execute(evidence_stmt.where(FieldEvidence.linked_entity_id.in_(entity_ids))).scalars()
        )
        # Страховка для моков/старых БД: не используем evidence чужой карточки, даже если
        # провайдер вернул более широкий набор, чем ожидалось из SQL-фильтра.
        scoped_evidence = [ev for ev in scoped_evidence if ev.linked_entity_id in entity_ids]
    evidence_by_doc: dict[UUID, list[FieldEvidence]] = {}
    for ev in scoped_evidence:
        if ev.source_document_id is not None:
            evidence_by_doc.setdefault(ev.source_document_id, []).append(ev)
    return scoped_evidence, evidence_by_doc, evidence_stmt


def _routes_for_document(
    doc: SourceDocument, doc_pages: list[DocumentPage], doc_evidence: list[FieldEvidence]
) -> list[str]:
    """Маршруты извлечения: из evidence, иначе по формату/страницам документа."""
    routes_set: set[str] = {ev.extraction_route for ev in doc_evidence if ev.extraction_route}
    if not routes_set:
        fmt = (doc.source_format or "").upper()
        if fmt in {"XLSX", "XLS", "CSV", "TSV"}:
            routes_set.add("DETERMINISTIC")
        elif fmt in {"JPEG", "JPG", "PNG", "WEBP", "TIFF", "GIF"}:
            routes_set.add("LLM")
        elif fmt == "PDF":
            if any(getattr(p, "rendered_storage_key", None) for p in doc_pages):
                routes_set.add("LLM")
            elif any(getattr(p, "ocr_payload", None) for p in doc_pages):
                routes_set.add("OCR_LAYOUT")
            else:
                routes_set.add("DETERMINISTIC")
        else:
            routes_set.add("DETERMINISTIC")
    return sorted(routes_set, key=lambda r: (_ROUTE_PRIORITY.get(r, 99), r))


def _locations_from_evidence(
    doc_evidence: list[FieldEvidence], base_preview_url: str | None
) -> list[CardSourceLocationOut]:
    """Уникальные локации (страница/лист) из evidence документа."""
    seen_loc_keys: set[tuple[int | None, str | None, str]] = set()
    locations: list[CardSourceLocationOut] = []
    for ev in doc_evidence:
        loc = (ev.source_locator or "").strip()
        if not loc:
            continue
        page_no, sheet_name = _parse_location(loc)
        if page_no is None and sheet_name is None:
            continue
        key = (page_no, sheet_name, f"p:{page_no}|s:{sheet_name}")
        if key in seen_loc_keys:
            continue
        seen_loc_keys.add(key)
        loc_preview = (
            f"{base_preview_url}?page={page_no}" if base_preview_url and page_no is not None else base_preview_url
        )
        locations.append(
            CardSourceLocationOut(
                locator=loc,
                page_number=page_no,
                sheet_name=sheet_name,
                preview_url=loc_preview,
            )
        )
    return locations


def _finalize_locations(
    locations: list[CardSourceLocationOut], doc_pages: list[DocumentPage], base_preview_url: str | None
) -> list[CardSourceLocationOut]:
    """Дополняет локации страницами (если evidence нет) и сортирует; скрывает лишние."""
    total_pages = len(doc_pages)
    if not locations and total_pages > 1:
        locations = [
            CardSourceLocationOut(
                locator=f"page={page.page_number}",
                page_number=page.page_number,
                sheet_name=None,
                preview_url=f"{base_preview_url}?page={page.page_number}" if base_preview_url else None,
            )
            for page in doc_pages[:10]
        ]
    locations.sort(key=lambda item: (item.page_number or 0, item.sheet_name or "", item.locator))
    # Если в документе ровно 1 страница и нет разных листов — отдельные локации не дублируем.
    has_multiple_places = total_pages > 1 or len(locations) > 1 or any(loc.sheet_name for loc in locations)
    return locations if has_multiple_places else []


def _build_card_source(
    card: ProductCard,
    doc: SourceDocument,
    doc_pages: list[DocumentPage],
    doc_evidence: list[FieldEvidence],
) -> CardSourceOut:
    """Строка ответа с исходным файлом карточки."""
    can_preview = _is_previewable_document(doc, doc_pages)
    file_url = f"/api/v1/cards/{card.card_id}/sources/{doc.id}/preview"
    base_preview_url = file_url if can_preview else None
    locations = _finalize_locations(
        _locations_from_evidence(doc_evidence, base_preview_url), doc_pages, base_preview_url
    )
    return CardSourceOut(
        document_id=doc.id,
        filename=_basename_only(doc.original_filename),
        source_format=doc.source_format,
        mime_type=doc.detected_mime_type or doc.declared_mime_type,
        extraction_routes=_routes_for_document(doc, doc_pages, doc_evidence),
        total_pages=len(doc_pages),
        locations=locations,
        preview_url=base_preview_url,
        file_url=file_url,
        can_preview=can_preview,
    )


def sources_for_card(session: Session, card: ProductCard) -> list[CardSourceOut]:
    """Собирает исходные файлы только для конкретной карточки.

    Evidence задачи не смешиваем между товарами: показываем файлы, evidence которых
    привязан к `product_id` / `variant_id` карточки. Для legacy-карточек без таких
    привязок оставляем только файлы, совпадающие с целевой строкой/документом карточки.
    Если карточка старая и не хранит ни маркера строки, ни документа, файлы не отдаём.
    """
    docs = list(
        session.execute(
            select(SourceDocument)
            .where(SourceDocument.processing_job_id == card.processing_job_id)
            .order_by(SourceDocument.created_at, SourceDocument.id)
        ).scalars()
    )
    if not docs:
        return []

    doc_ids = [doc.id for doc in docs]
    pages_rows = list(
        session.execute(
            select(DocumentPage).where(DocumentPage.source_document_id.in_(doc_ids)).order_by(DocumentPage.page_number)
        ).scalars()
    )
    pages_by_doc: dict[UUID, list[DocumentPage]] = {}
    for page in pages_rows:
        pages_by_doc.setdefault(page.source_document_id, []).append(page)

    scoped_evidence, evidence_by_doc, evidence_stmt = _load_card_evidence(session, card, doc_ids)
    selected_docs = [doc for doc in docs if doc.id in evidence_by_doc]
    if not scoped_evidence:
        job_evidence = list(session.execute(evidence_stmt).scalars())
        selected_docs = _fallback_docs_for_card(docs, card, pages_by_doc, job_evidence)
        # Показываем локации/маршруты выбранных документов по их evidence задачи,
        # иначе fallback-источники пришли бы без страницы/листа и без бейджа маршрута.
        for ev in job_evidence:
            if ev.source_document_id is not None:
                evidence_by_doc.setdefault(ev.source_document_id, []).append(ev)

    return [
        _build_card_source(card, doc, pages_by_doc.get(doc.id, []), evidence_by_doc.get(doc.id, []))
        for doc in selected_docs
    ]
