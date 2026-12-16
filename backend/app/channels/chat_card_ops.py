"""Адаптер Telegram-канала к доменным сервисам карточек, экспорта и публикации."""

from __future__ import annotations

import copy
from dataclasses import dataclass
import re
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.exports import DEFAULT_MAPPING_CODE
from app.channels.chat_field_hints import ChatFieldHints, hints_from_snapshot, merge_hint_snapshots
from app.channels.telegram_format import (
    ensure_telegram_width,
    escape_html,
    human_approval_label,
    truncate_label,
)
from app.channels.telegram_keyboards import CARDS_PAGE_SIZE
from app.config import Settings
from app.domain.normalization import format_money_amount, normalize_currency, parse_decimal_amount
from app.errors import AppError, ErrorCategory
from app.export.mapping_resolver import load_mapping_or_error
from app.export.service import ExportContext, ExportService, S3ExportStorage, export_card_from_orm
from app.logging_config import get_logger
from app.marketplace.woocommerce.adapter import build_woocommerce_adapter
from app.models import ExportArtifact, ProcessingJob, ProductCard
from app.schemas.enums import ApprovalStatus, ClarificationStatus
from app.services import card_versioning as versioning
from app.services.card_versioning.queries import current_locales, list_locales, locale_to_dict
from app.services.card_versioning.types import EDITABLE_TEXT_FIELDS
from app.services.card_versioning.versions import spawn_version
from app.services.clarification import list_clarifications
from app.services.job_progress import build_job_progress
from app.services.marketplace_publishing.service import publish_card
from app.services.s3 import S3StorageService

_DIRECT_TEXT_EDIT_FIELDS = frozenset({"title", "description"}) & EDITABLE_TEXT_FIELDS

logger = get_logger(__name__)


@dataclass(frozen=True, slots=True)
class CardListPage:
    """Страница списка карточек для inline-клавиатуры."""

    header_html: str
    items: list[tuple[str, str, UUID]]  # short, label, full id
    page: int
    total_pages: int
    total_cards: int


@dataclass(frozen=True, slots=True)
class CardPreview:
    """Краткое превью карточки для чата."""

    card_id: UUID
    job_id: UUID
    html: str
    version: int
    fingerprint: str
    approval_status: str
    title: str


def list_job_cards(session: Session, job_id: UUID) -> list[ProductCard]:
    """Актуальные карточки задачи."""
    return list(
        session.execute(
            select(ProductCard)
            .where(ProductCard.processing_job_id == job_id, ProductCard.is_latest.is_(True))
            .order_by(ProductCard.created_at.asc(), ProductCard.card_id)
        ).scalars()
    )


def store_job_chat_field_hints(
    job: ProcessingJob,
    hints: ChatFieldHints | dict[str, Any],
    *,
    mark_unapplied: bool = True,
) -> None:
    """Пишет подсказки полей в settings_snapshot задачи (без task_description)."""
    payload = hints.to_snapshot() if isinstance(hints, ChatFieldHints) else dict(hints)
    if not payload:
        return
    snap = dict(job.settings_snapshot or {})
    merged = merge_hint_snapshots(snap.get("chat_field_hints"), payload)
    if mark_unapplied:
        merged.pop("applied", None)
    snap["chat_field_hints"] = merged
    job.settings_snapshot = snap


def apply_job_chat_field_hints(session: Session, job: ProcessingJob) -> int:
    """Применяет chat_field_hints ко всем актуальным карточкам задачи; 0 если нечего делать.

    Пока карточек ещё нет — подсказки оставляем не applied, чтобы применить после генерации.
    """
    snap = dict(job.settings_snapshot or {})
    raw = snap.get("chat_field_hints")
    if not isinstance(raw, dict) or raw.get("applied"):
        return 0
    hints = hints_from_snapshot(raw)
    if hints is None:
        snap["chat_field_hints"] = {**raw, "applied": True}
        job.settings_snapshot = snap
        return 0
    cards = list_job_cards(session, job.id)
    if not cards:
        return 0
    applied = 0
    for card in cards:
        if _apply_hints_to_card(session, card.card_id, hints):
            applied += 1
    snap["chat_field_hints"] = {**raw, **hints.to_snapshot(), "applied": True}
    job.settings_snapshot = snap
    session.flush()
    return applied


def apply_hints_to_card(session: Session, card_id: UUID, hints: ChatFieldHints) -> bool:
    """Применяет подсказки к одной карточке; True если создалась новая версия."""
    return _apply_hints_to_card(session, card_id, hints)


def _apply_hints_to_card(session: Session, card_id: UUID, hints: ChatFieldHints) -> bool:
    changed = False
    if hints.price_amount:
        currency = normalize_currency(hints.currency) if hints.currency else None
        if currency is None:
            currency = "RUB"
        amount = parse_decimal_amount(hints.price_amount)
        if amount is not None:
            versioning.edit_card(
                session,
                card_id,
                price={"amount": format_money_amount(amount, currency), "currency": currency},
                change_source="CHAT_FIELD_HINTS",
            )
            changed = True
    field_edits: dict[str, Any] = {}
    if hints.title:
        field_edits["title"] = hints.title
    if hints.description:
        field_edits["description"] = hints.description
    if field_edits:
        # Правки из чата должны попадать и в видимую строку локали: Mini App
        # показывает `product_card_locales`, а не только payload.fields.
        current = versioning.get_latest_card(session, card_id)
        locales = [locale_to_dict(row) for row in list_locales(session, current)]
        locale_edits: dict[str, dict[str, Any]] = {}
        for item in locales:
            if item.get("is_original"):
                locale_edits[item["locale"]] = dict(field_edits)
                break
        if not locale_edits and locales:
            # У карточки нет строки исходной локали (данные старого импорта/миграции) —
            # правку кладём в первую доступную, чтобы она не потерялась в UI.
            locale_edits[locales[0]["locale"]] = dict(field_edits)
            logger.info(
                "chat_hints_locale_fallback",
                card_id=str(card_id),
                locale=locales[0]["locale"],
            )
        versioning.edit_card(
            session,
            card_id,
            field_edits=field_edits,
            locale_edits=locale_edits,
            change_source="CHAT_FIELD_HINTS",
        )
        logger.info(
            "chat_hints_applied",
            card_id=str(card_id),
            fields=sorted(field_edits.keys()),
            locales=sorted(locale_edits.keys()),
        )
        changed = True
    if hints.sku:
        current = versioning.get_latest_card(session, card_id)
        payload = copy.deepcopy(current.payload if isinstance(current.payload, dict) else {})
        facts = dict(payload.get("facts") or {})
        if str(facts.get("sku") or "").strip() != hints.sku:
            facts["sku"] = hints.sku
            payload["facts"] = facts
            origins = dict(payload.get("field_origins") or {})
            origins["sku"] = "USER_INPUT"
            payload["field_origins"] = origins
            locales = current_locales(session, current)
            spawn_version(
                session,
                current,
                payload=payload,
                locales=locales,
                change_source="CHAT_FIELD_HINTS",
                change_payload={"fields": ["sku"], "actor": "telegram"},
            )
            changed = True
    return changed


def cards_page(session: Session, job_id: UUID, page: int = 0) -> CardListPage:
    """Страница карточек (page size = CARDS_PAGE_SIZE)."""
    cards = list_job_cards(session, job_id)
    total = len(cards)
    total_pages = max(1, (total + CARDS_PAGE_SIZE - 1) // CARDS_PAGE_SIZE) if total else 1
    page = max(0, min(page, total_pages - 1))
    chunk = cards[page * CARDS_PAGE_SIZE : (page + 1) * CARDS_PAGE_SIZE]
    items: list[tuple[str, str, UUID]] = []
    for card in chunk:
        title = _card_title(card)
        sku = str((card.payload or {}).get("facts", {}).get("sku") or "")
        label = truncate_label(f"{title}" + (f" · {sku}" if sku else ""))
        short = str(card.card_id).replace("-", "")[:8]
        items.append((short, label, card.card_id))
    header = f"<b>Карточки задачи</b> · {total}"
    if total_pages > 1:
        header += f" · стр. {page + 1}/{total_pages}"
    return CardListPage(
        header_html=ensure_telegram_width(header),
        items=items,
        page=page,
        total_pages=total_pages if total else 1,
        total_cards=total,
    )


def preview_card(session: Session, card_id: UUID, *, notice: str | None = None) -> CardPreview:
    """HTML-превью актуальной версии карточки.

    ``notice`` — короткий статус над карточкой («Правка применена.» и т.п.),
    чтобы не слать отдельное узкое сообщение перед превью.
    """
    card = versioning.get_latest_card(session, card_id)
    payload: dict[str, Any] = card.payload if isinstance(card.payload, dict) else {}
    raw_fields = payload.get("fields")
    fields: dict[str, Any] = raw_fields if isinstance(raw_fields, dict) else {}
    raw_facts = payload.get("facts")
    facts: dict[str, Any] = raw_facts if isinstance(raw_facts, dict) else {}
    title = escape_html(_card_title(card))
    sku_raw = str(facts.get("sku") or "").strip()
    # SKU и цену показываем всегда: пустые обязательные поля — «—», не скрываем.
    sku_part = f"SKU: <code>{escape_html(sku_raw)}</code>" if sku_raw else "SKU: —"
    price_s = _format_price_label(payload, facts).strip() or "—"
    price_part = f"Цена: {escape_html(price_s)}"
    meta_line = f"{sku_part} · {price_part}"
    # Правки пишутся в fields; facts — исходник. Превью показывает актуальное.
    description = str(fields.get("description") or facts.get("description") or "").strip()
    if len(description) > 280:
        description = description[:279].rstrip() + "…"
    desc_html = escape_html(description) if description else "<i>без описания</i>"
    status = escape_html(human_approval_label(card.approval_status))
    # Без технического хвоста «f4173850 · v1» — id/версия не нужны в чате.
    body = f"<b>{title}</b>\n{meta_line}\nСтатус: {status}\n\n{desc_html}"
    if notice:
        notice_html = escape_html(notice.strip())
        body = f"{notice_html}\n\n{body}"
    html = ensure_telegram_width(body)
    return CardPreview(
        card_id=card.card_id,
        job_id=card.processing_job_id,
        html=html,
        version=card.version,
        fingerprint=card.fingerprint,
        approval_status=card.approval_status,
        title=_card_title(card),
    )


def approve_or_reject(
    session: Session,
    card_id: UUID,
    *,
    decision: ApprovalStatus,
    reviewer: str,
) -> ProductCard:
    """Одобрение/отклонение актуальной версии."""
    card = versioning.get_latest_card(session, card_id)
    updated = versioning.decide_card(
        session,
        card_id,
        decision=decision,
        version=card.version,
        fingerprint=card.fingerprint,
        reviewer=reviewer,
    )
    session.commit()
    return updated


def apply_freeform_edit(
    session: Session,
    card_id: UUID,
    text: str,
    *,
    target_field: str | None = None,
    agent: Any | None = None,
) -> None:
    """Прямая правка title/description/price или свободный apply_user_request (как Mini App)."""
    cleaned = text.strip()
    if not cleaned:
        raise AppError(
            code="EMPTY_EDIT",
            message="Пустая правка — пришлите текст.",
            category=ErrorCategory.BUSINESS_VALIDATION,
            http_status=422,
            retryable=False,
        )
    if target_field in _DIRECT_TEXT_EDIT_FIELDS:
        versioning.edit_card(session, card_id, field_edits={target_field: cleaned})
        session.commit()
        return
    if target_field == "price":
        card = versioning.get_latest_card(session, card_id)
        versioning.edit_card(session, card_id, price=_parse_price_edit(cleaned, card))
        session.commit()
        return
    versioning.apply_user_request(
        session,
        card_id,
        cleaned,
        target_field=target_field,
        agent=agent,
    )
    session.commit()


def job_status_html(session: Session, job: ProcessingJob) -> str:
    """Краткая картина прогресса задачи."""
    from app.channels.telegram_format import format_telegram_job_progress_html, human_stage_label

    progress = build_job_progress(session, job)
    workflow_label = human_stage_label(job.workflow_status)
    ingest_kind = (job.settings_snapshot or {}).get("telegram_ingest_kind")
    progress_line = format_telegram_job_progress_html(
        workflow_status=job.workflow_status,
        percent=progress.percent,
        current_stage=progress.current_stage,
        cards_total=progress.cards_total,
        cards_expected=progress.cards_expected,
        files_done=progress.files_done,
        files_total=progress.files_total,
        retry_files_done=progress.retry_files_done,
        retry_files_total=progress.retry_files_total,
        ingest_kind=ingest_kind,
    )
    return (
        f"<b>Статус задачи</b>\n"
        f"<code>{escape_html(str(job.id))}</code>\n"
        f"Статус: {escape_html(workflow_label)}\n"
        f"Прогресс: {progress_line}\n"
        f"Карточек: {progress.cards_total} · уточнений: {progress.open_clarifications}"
    )


def open_clarifications_count(session: Session, job_id: UUID) -> int:
    items = list_clarifications(session, job_id)
    return sum(1 for item in items if item.status != ClarificationStatus.RESOLVED.value)


def export_job(session: Session, settings: Settings, job: ProcessingJob) -> list[ExportArtifact]:
    """Создаёт экспорт через ExportService (как HTTP)."""
    mapping = load_mapping_or_error(settings, DEFAULT_MAPPING_CODE)
    rows = list_job_cards(session, job.id)
    storage = S3ExportStorage(S3StorageService(settings), settings.s3_storage_bucket)
    service = ExportService(storage)
    results = service.export(
        session,
        job,
        [export_card_from_orm(row) for row in rows],
        mapping,
        ExportContext(),
    )
    session.commit()
    return [r.artifact for r in results]


def list_export_artifacts(session: Session, job_id: UUID) -> list[ExportArtifact]:
    return list(
        session.execute(
            select(ExportArtifact)
            .where(ExportArtifact.processing_job_id == job_id)
            .order_by(ExportArtifact.created_at.desc())
        ).scalars()
    )


@dataclass(frozen=True, slots=True)
class TelegramExportFile:
    """Файл экспорта для отправки в чат (не localhost URL)."""

    format: str
    filename: str
    data: bytes
    content_type: str


def pack_export_files_for_telegram(
    session: Session,
    settings: Settings,
    job: ProcessingJob,
) -> list[TelegramExportFile]:
    """Создаёт артефакты и читает байты из S3 — для send_document в Telegram."""
    artifacts = export_job(session, settings, job)
    if not artifacts:
        artifacts = list_export_artifacts(session, job.id)
    # По одному свежему файлу на формат (list_export_artifacts — новые сверху).
    picked: dict[str, ExportArtifact] = {}
    for art in artifacts:
        fmt = str(art.format or "").strip().upper()
        if fmt and fmt not in picked:
            picked[fmt] = art
    s3 = S3StorageService(settings)
    bucket = settings.s3_storage_bucket
    files: list[TelegramExportFile] = []
    job_short = str(job.id).replace("-", "")[:8]
    for fmt, art in picked.items():
        data = s3.get_object_bytes(bucket=bucket, key=art.storage_key)
        ext = fmt.lower() if fmt in {"JSON", "CSV"} else "bin"
        content_type = {
            "JSON": "application/json",
            "CSV": "text/csv",
        }.get(fmt, "application/octet-stream")
        files.append(
            TelegramExportFile(
                format=fmt,
                filename=f"export-{job_short}.{ext}",
                data=data,
                content_type=content_type,
            )
        )
    return files


def publish_one(session: Session, settings: Settings, card_id: UUID) -> Any:
    """Публикация карточки в WooCommerce через доменный сервис."""
    adapter = build_woocommerce_adapter(settings)
    result = publish_card(session, card_id, adapter, settings)
    session.commit()
    return result


def _card_title(card: ProductCard) -> str:
    payload: dict[str, Any] = card.payload if isinstance(card.payload, dict) else {}
    raw_fields = payload.get("fields")
    fields: dict[str, Any] = raw_fields if isinstance(raw_fields, dict) else {}
    raw_facts = payload.get("facts")
    facts: dict[str, Any] = raw_facts if isinstance(raw_facts, dict) else {}
    title = fields.get("title") or facts.get("title") or facts.get("model") or facts.get("sku")
    return str(title or f"Карточка {str(card.card_id)[:8]}")


def _format_price_label(payload: dict[str, Any], facts: dict[str, Any]) -> str:
    """Актуальная цена: payload.price, иначе facts.price/currency."""
    raw = payload.get("price")
    if isinstance(raw, dict):
        amount = raw.get("amount")
        currency = raw.get("currency") or ""
        if amount is not None and str(amount).strip():
            return f"{amount} {currency}".strip()
    price = facts.get("price")
    currency = facts.get("currency") or ""
    if price is not None and str(price).strip():
        return f"{price} {currency}".strip()
    return "—"


def _parse_price_edit(text: str, card: ProductCard) -> dict[str, str]:
    """Разбирает «200», «200 USD» и т.п.; валюту берёт из текста или текущей карточки."""
    amount = parse_decimal_amount(text)
    if amount is None:
        raise AppError(
            code="INVALID_PRICE",
            message="Не понял цену. Пример: 200 USD",
            category=ErrorCategory.BUSINESS_VALIDATION,
            http_status=422,
            retryable=False,
        )
    remainder = re.sub(r"[\d\s.,]+", " ", text).strip()
    currency = normalize_currency(remainder) if remainder else None
    if currency is None:
        payload: dict[str, Any] = card.payload if isinstance(card.payload, dict) else {}
        raw_price = payload.get("price")
        existing: dict[str, Any] = raw_price if isinstance(raw_price, dict) else {}
        raw_facts = payload.get("facts")
        facts: dict[str, Any] = raw_facts if isinstance(raw_facts, dict) else {}
        currency = normalize_currency(str(existing.get("currency") or "")) or normalize_currency(
            str(facts.get("currency") or "")
        )
    if currency is None:
        raise AppError(
            code="INVALID_PRICE",
            message="Укажите валюту, например: 200 USD",
            category=ErrorCategory.BUSINESS_VALIDATION,
            http_status=422,
            retryable=False,
        )
    return {"amount": format_money_amount(amount, currency), "currency": currency}
