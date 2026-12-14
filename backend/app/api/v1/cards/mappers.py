"""Преобразование доменных моделей карточек в ответы API."""

from __future__ import annotations

from pathlib import Path
import re
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.card_content.constants import FIELD_ORIGIN_POLICY
from app.agents.card_content.generators import reconcile_generated_text_origins
from app.api.v1.cards.schemas import (
    CardDetail,
    CardSourceLocationOut,
    CardSourceOut,
    CardSummary,
    ClarificationOut,
    EditResponse,
    FieldReviewItemOut,
    LocaleOut,
    MediaOut,
)
from app.errors import AppError
from app.models import (
    DocumentPage,
    FieldEvidence,
    FieldReviewItem,
    ProductCard,
    ProductMedia,
    SourceDocument,
    UserClarification,
)
from app.schemas.enums import ClarificationStatus
from app.services import card_versioning as versioning
from app.services.clarification import list_clarifications
from app.services.content_profile import ContentProfileContract
from app.services.localization import ORIGINAL_LABELS
from app.services.readiness import ReadinessReport, compute_readiness


def summary(card: ProductCard) -> CardSummary:
    fields = (card.payload.get("fields") or {}) if isinstance(card.payload, dict) else {}
    return CardSummary(
        card_id=card.card_id,
        version=card.version,
        fingerprint=card.fingerprint,
        approval_status=card.approval_status,
        processing_job_id=card.processing_job_id,
        category_code=card.category_code,
        category_path=card.category_path,
        title=fields.get("title"),
        price=card.payload.get("price"),
    )


def locale_out(item: dict[str, Any]) -> LocaleOut:
    extra = dict(item.get("fields") or {})
    return LocaleOut(
        locale=item["locale"],
        title=item.get("title"),
        description=item.get("description"),
        original_title=item.get("original_title"),
        original_description=item.get("original_description"),
        original_language=item.get("original_language"),
        is_original=bool(item.get("is_original")),
        origin_label=str(extra.get("origin_label") or ORIGINAL_LABELS["ru"]),
        fields=extra,
    )


def media_for_card(session: Session, card: ProductCard) -> list[MediaOut]:
    if card.product_id is None:
        return []
    rows = session.execute(
        select(ProductMedia).where(ProductMedia.product_id == card.product_id).order_by(ProductMedia.created_at)
    ).scalars()
    media = card.payload.get("media") or {}
    excluded = set(media.get("excluded") or [])
    primary = media.get("primary")
    return [
        MediaOut(
            id=row.id,
            storage_key=row.storage_key,
            mime_type=row.mime_type,
            width=row.width,
            height=row.height,
            is_exact_duplicate=row.is_exact_duplicate,
            is_primary=str(row.id) == str(primary),
            is_excluded=str(row.id) in excluded,
            content_url=f"/api/v1/cards/{card.card_id}/media/{row.id}/content",
        )
        for row in rows
    ]


def clarification_out(item: UserClarification) -> ClarificationOut:
    return ClarificationOut(
        id=item.id,
        question_id=item.question_id,
        question_version=item.question_version,
        scope_type=item.scope_type,
        target_field=item.target_field,
        reason=item.reason,
        question_text=item.question_text,
        is_blocking=item.is_blocking,
        answer_options=list(item.answer_options),
        answer_text=item.answer_text,
        status=item.status,
    )


def approval_current(session: Session, card: ProductCard) -> bool:
    try:
        versioning.assert_approval_current(session, card.card_id)
    except AppError:
        return False
    return True


def review_items(session: Session, card: ProductCard) -> list[FieldReviewItemOut]:
    anchors = select(ProductCard.id).where(ProductCard.card_id == card.card_id)
    items = list(
        session.execute(
            select(FieldReviewItem)
            .where(FieldReviewItem.product_card_id.in_(anchors))
            .order_by(FieldReviewItem.created_at)
        ).scalars()
    )
    evidence_ids = [item.evidence_id for item in items if item.evidence_id is not None]
    evidence_by_id: dict[UUID, FieldEvidence] = {}
    if evidence_ids:
        for row in session.execute(select(FieldEvidence).where(FieldEvidence.id.in_(evidence_ids))).scalars():
            evidence_by_id[row.id] = row
    out: list[FieldReviewItemOut] = []
    for item in items:
        linked = evidence_by_id.get(item.evidence_id) if item.evidence_id is not None else None
        out.append(
            FieldReviewItemOut(
                id=item.id,
                target_field=item.target_field,
                status=item.status,
                reason=item.reason,
                candidate_value=item.candidate_value,
                evidence_id=item.evidence_id,
                source_type=linked.source_type if linked else None,
                publisher_domain=linked.publisher_domain if linked else None,
                canonical_url=linked.canonical_url if linked else None,
            )
        )
    return out


def readiness(
    session: Session,
    card: ProductCard,
    profile: ContentProfileContract,
    media: list[MediaOut],
    *,
    clarifications: list[UserClarification] | None = None,
    approval_current_value: bool | None = None,
) -> ReadinessReport:
    job_clarifications = (
        list_clarifications(session, card.processing_job_id) if clarifications is None else clarifications
    )
    blocking = [
        item for item in job_clarifications if item.is_blocking and item.status != ClarificationStatus.RESOLVED.value
    ]
    approved_value = approval_current(session, card) if approval_current_value is None else approval_current_value
    return compute_readiness(
        payload=card.payload,
        category_code=card.category_code,
        locales=[versioning.locale_to_dict(row) for row in versioning.list_locales(session, card)],
        media_count=len(media),
        open_blocking_clarifications=len(blocking),
        approval_current=approved_value,
        profile=profile,
    )


def presented_card_payload(card: ProductCard, profile: ContentProfileContract) -> tuple[dict[str, Any], dict[str, str]]:
    """Отдаёт payload и происхождения полей; старые карточки без политики приводит к шаблону."""
    raw = card.payload if isinstance(card.payload, dict) else {}
    payload = dict(raw)
    raw_generation = payload.get("generation")
    generation: dict[str, Any] = raw_generation if isinstance(raw_generation, dict) else {}
    origins = dict(payload.get("field_origins") or {})
    if generation.get("field_origin_policy") == FIELD_ORIGIN_POLICY:
        return payload, origins
    raw_fields = payload.get("fields")
    raw_facts = payload.get("facts")
    fields: dict[str, Any] = raw_fields if isinstance(raw_fields, dict) else {}
    facts: dict[str, Any] = raw_facts if isinstance(raw_facts, dict) else {}
    locale_raw = generation.get("locale")
    locale = locale_raw if isinstance(locale_raw, str) and locale_raw else "ru"
    origins = reconcile_generated_text_origins(
        origins,
        fields=fields,
        facts=facts,
        profile=profile,
        locale=locale,
    )
    payload["field_origins"] = origins
    return payload, origins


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


def sources_for_card(session: Session, card: ProductCard) -> list[CardSourceOut]:
    """Собирает список исходных файлов карточки, мест в документе и способов извлечения."""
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

    evidence_rows = list(
        session.execute(
            select(FieldEvidence).where(
                FieldEvidence.processing_job_id == card.processing_job_id,
                FieldEvidence.source_document_id.in_(doc_ids),
            )
        ).scalars()
    )
    entity_ids = {eid for eid in (card.product_id, card.variant_id) if eid is not None}
    linked_evidence = [ev for ev in evidence_rows if ev.linked_entity_id in entity_ids] if entity_ids else []
    scoped_evidence = linked_evidence if linked_evidence else evidence_rows

    evidence_by_doc: dict[UUID, list[FieldEvidence]] = {}
    for ev in scoped_evidence:
        if ev.source_document_id is not None:
            evidence_by_doc.setdefault(ev.source_document_id, []).append(ev)

    # Если для карточки нашлись привязанные evidence, показываем только задействованные файлы.
    selected_docs = [doc for doc in docs if doc.id in evidence_by_doc] if linked_evidence else docs

    out: list[CardSourceOut] = []
    for doc in selected_docs:
        doc_pages = pages_by_doc.get(doc.id, [])
        doc_evidence = evidence_by_doc.get(doc.id, [])
        can_preview = _is_previewable_document(doc, doc_pages)
        file_url = f"/api/v1/cards/{card.card_id}/sources/{doc.id}/preview"
        base_preview_url = file_url if can_preview else None

        routes_set: set[str] = set()
        for ev in doc_evidence:
            if ev.extraction_route:
                routes_set.add(ev.extraction_route)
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
        routes = sorted(routes_set, key=lambda r: (_ROUTE_PRIORITY.get(r, 99), r))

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

        total_pages = len(doc_pages)
        if not locations and total_pages > 1:
            for page in doc_pages[:10]:
                locations.append(
                    CardSourceLocationOut(
                        locator=f"page={page.page_number}",
                        page_number=page.page_number,
                        sheet_name=None,
                        preview_url=f"{base_preview_url}?page={page.page_number}" if base_preview_url else None,
                    )
                )

        locations.sort(key=lambda item: (item.page_number or 0, item.sheet_name or "", item.locator))
        # Если в документе ровно 1 страница и нет разных листов — отдельные локации не дублируем.
        has_multiple_places = total_pages > 1 or len(locations) > 1 or any(loc.sheet_name for loc in locations)
        if not has_multiple_places:
            locations = []

        out.append(
            CardSourceOut(
                document_id=doc.id,
                filename=_basename_only(doc.original_filename),
                source_format=doc.source_format,
                mime_type=doc.detected_mime_type or doc.declared_mime_type,
                extraction_routes=routes,
                total_pages=total_pages,
                locations=locations,
                preview_url=base_preview_url,
                file_url=file_url,
                can_preview=can_preview,
            )
        )
    return out


def detail(session: Session, card: ProductCard, profile: ContentProfileContract) -> CardDetail:
    media = media_for_card(session, card)
    sources = sources_for_card(session, card)
    job_clarifications = list_clarifications(session, card.processing_job_id)
    open_items = [
        clarification_out(item) for item in job_clarifications if item.status != ClarificationStatus.RESOLVED.value
    ]
    is_approval_current = approval_current(session, card)
    payload, field_origins = presented_card_payload(card, profile)
    return CardDetail(
        **summary(card).model_dump(),
        payload=payload,
        field_origins=field_origins,
        locales=[locale_out(versioning.locale_to_dict(row)) for row in versioning.list_locales(session, card)],
        review_items=review_items(session, card),
        media=media,
        sources=sources,
        clarifications=open_items,
        readiness=readiness(
            session,
            card,
            profile,
            media,
            clarifications=job_clarifications,
            approval_current_value=is_approval_current,
        ),
        approval_current=is_approval_current,
    )


def edit_response(result: versioning.VersionResult) -> EditResponse:
    return EditResponse(created_new_version=result.created, card=summary(result.card))
