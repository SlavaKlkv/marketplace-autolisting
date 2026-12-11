"""Применение снимка курсов к карточке / задаче."""

from __future__ import annotations

import copy
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.card_fingerprint import card_fingerprint
from app.models import ProductCard
from app.providers.fx import SnapshotExchangeRates
from app.services.card_versioning.queries import current_locales, get_latest_card
from app.services.card_versioning.types import VersionResult
from app.services.card_versioning.versions import spawn_version
from app.services.localization import price_display


def apply_fx_to_card(
    session: Session,
    current: ProductCard,
    snapshot: SnapshotExchangeRates,
    *,
    actor: str | None = "system",
) -> VersionResult:
    """Обновляет отображаемые цены на уже загруженной актуальной карточке."""
    payload = copy.deepcopy(current.payload)
    payload["fx"] = snapshot.summary()
    locales = current_locales(session, current)
    for item in locales:
        item["fields"]["price_display"] = price_display(payload.get("price"), item["locale"], snapshot)
    if card_fingerprint(payload, locales) == current.fingerprint:
        return VersionResult(current, created=False)
    new = spawn_version(
        session,
        current,
        payload=payload,
        locales=locales,
        change_source="FX_CHANGE",
        change_payload={
            "actor": actor,
            "from_snapshot": (current.payload.get("fx") or {}).get("snapshot_fingerprint"),
            "to_snapshot": snapshot.fingerprint,
        },
    )
    return VersionResult(new, created=True)


def apply_fx_snapshot(
    session: Session,
    card_id: UUID,
    snapshot: SnapshotExchangeRates,
    *,
    actor: str | None = "system",
) -> VersionResult:
    """Применяет курс: меняет отображаемые цены и создаёт новую PENDING-версию, если снимок отличается."""
    return apply_fx_to_card(session, get_latest_card(session, card_id), snapshot, actor=actor)


def apply_fx_snapshot_to_job(
    session: Session,
    processing_job_id: UUID,
    snapshot: SnapshotExchangeRates,
    *,
    actor: str | None = "system",
) -> list[VersionResult]:
    """Применяет один снимок курса ко всем актуальным карточкам задачи без повторной загрузки по id."""
    cards = list(
        session.execute(
            select(ProductCard).where(
                ProductCard.processing_job_id == processing_job_id, ProductCard.is_latest.is_(True)
            )
        ).scalars()
    )
    return [apply_fx_to_card(session, card, snapshot, actor=actor) for card in cards]
