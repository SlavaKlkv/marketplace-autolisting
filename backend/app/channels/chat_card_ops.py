"""Адаптер Telegram-канала к доменным сервисам карточек, экспорта и публикации."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.exports import DEFAULT_MAPPING_CODE
from app.channels.telegram_format import ensure_telegram_width, escape_html, truncate_label
from app.channels.telegram_keyboards import CARDS_PAGE_SIZE
from app.config import Settings
from app.export.mapping_resolver import load_mapping_or_error
from app.export.service import ExportContext, ExportService, S3ExportStorage, export_card_from_orm
from app.marketplace.woocommerce.adapter import build_woocommerce_adapter
from app.models import ExportArtifact, ProcessingJob, ProductCard
from app.schemas.enums import ApprovalStatus, ClarificationStatus
from app.services import card_versioning as versioning
from app.services.clarification import list_clarifications
from app.services.job_progress import build_job_progress
from app.services.marketplace_publishing.service import publish_card
from app.services.s3 import S3StorageService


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
    title = escape_html(_card_title(card))
    facts = (card.payload or {}).get("facts") or {}
    sku = escape_html(str(facts.get("sku") or "—"))
    price = facts.get("price")
    currency = facts.get("currency") or ""
    price_s = escape_html(f"{price} {currency}".strip() if price is not None else "—")
    description = str(facts.get("description") or "")
    if len(description) > 280:
        description = description[:279].rstrip() + "…"
    desc_html = escape_html(description) if description else "<i>без описания</i>"
    status = escape_html(card.approval_status)
    short_id = str(card.card_id).replace("-", "")[:8]
    body = (
        f"<b>{title}</b>\n"
        f"SKU: <code>{sku}</code> · {price_s}\n"
        f"Статус: <code>{status}</code>\n"
        f"\n{desc_html}\n"
        f"\n<code>{short_id}</code> · v{card.version}"
    )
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
    """Свободная правка через тот же apply_user_request, что и Mini App."""
    versioning.apply_user_request(
        session,
        card_id,
        text,
        target_field=target_field,
        agent=agent,
    )
    session.commit()


def job_status_html(session: Session, job: ProcessingJob) -> str:
    """Краткая картина прогресса задачи."""
    progress = build_job_progress(session, job)
    return (
        f"<b>Статус задачи</b>\n"
        f"<code>{escape_html(str(job.id))}</code>\n"
        f"Workflow: <code>{escape_html(job.workflow_status)}</code>\n"
        f"Прогресс: {progress.percent}% · этап: {escape_html(str(progress.current_stage or '—'))}\n"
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


def publish_one(session: Session, settings: Settings, card_id: UUID) -> Any:
    """Публикация карточки в WooCommerce через доменный сервис."""
    adapter = build_woocommerce_adapter(settings)
    result = publish_card(session, card_id, adapter, settings)
    session.commit()
    return result


def _card_title(card: ProductCard) -> str:
    facts = (card.payload or {}).get("facts") or {}
    title = facts.get("title") or facts.get("model") or facts.get("sku")
    return str(title or f"Карточка {str(card.card_id)[:8]}")
