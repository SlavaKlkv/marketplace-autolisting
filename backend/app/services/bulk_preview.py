"""Режим Preview -> Diff -> Apply для массового обновления и публикации карточек."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, Field

from app.services.advisory_locks import advisory_locks
from app.services.cancellation import BulkRollbackManager, CancelCheck, check_cancelled
from app.services.health_audit import PreflightHealthSummary, audit_card_preflight
from app.services.occ_guard import ObservedCardGuard


class FieldDiff(BaseModel):
    """Изменение одного поля карточки."""

    field: str
    before: Any
    after: Any


class CardBulkPreviewItem(BaseModel):
    """Предпросмотр изменений, ETag и pre-flight статус для одной карточки."""

    card_id: str
    current_etag: str
    diffs: list[FieldDiff] = Field(default_factory=list)
    preflight: PreflightHealthSummary


class BulkPreviewResult(BaseModel):
    """Сводный результат Preview-фазы с expected_versions для последующего Apply."""

    items: list[CardBulkPreviewItem]
    expected_versions: dict[str, str]
    has_blocking_errors: bool


@dataclass(frozen=True)
class CardSnapshot:
    """Минимальный снимок карточки для Preview/Apply."""

    card_id: str
    version_number: int
    payload: dict[str, Any]


def build_bulk_preview(
    cards: Mapping[str, CardSnapshot],
    patches: Mapping[str, Mapping[str, Any]],
    *,
    require_images: bool = True,
) -> BulkPreviewResult:
    """Строит diff, pre-flight аудит и expected_versions для пакета карточек."""
    guard = ObservedCardGuard()
    items: list[CardBulkPreviewItem] = []

    for card_id in sorted(patches.keys()):
        snap = cards[card_id]
        patch = patches[card_id]
        etag = guard.observe(card_id, snap.version_number, snap.payload)

        merged = {**snap.payload, **patch}
        diffs = [
            FieldDiff(field=key, before=snap.payload.get(key), after=val)
            for key, val in sorted(patch.items())
            if snap.payload.get(key) != val
        ]
        preflight = audit_card_preflight(merged, require_images=require_images)
        items.append(
            CardBulkPreviewItem(
                card_id=card_id,
                current_etag=etag,
                diffs=diffs,
                preflight=preflight,
            )
        )

    return BulkPreviewResult(
        items=items,
        expected_versions=guard.snapshot_versions(),
        has_blocking_errors=any(item.preflight.status == "error" for item in items),
    )


def apply_bulk_changes(
    cards: Mapping[str, CardSnapshot],
    patches: Mapping[str, Mapping[str, Any]],
    expected_versions: Mapping[str, str],
    *,
    database_url: str,
    apply_fn: Callable[[str, dict[str, Any]], None],
    restore_fn: Callable[[str, dict[str, Any]], None],
    cancel_check: CancelCheck | None = None,
) -> list[str]:
    """Применяет пакет изменений под advisory locks с OCC-проверкой и LIFO-откатом при сбое."""
    card_ids = sorted(patches.keys())
    guard = ObservedCardGuard(expected_versions=expected_versions)
    rollback_mgr: BulkRollbackManager[dict[str, Any]] = BulkRollbackManager()
    applied: list[str] = []

    with advisory_locks(database_url, card_ids, scope="bulk_cards"):
        for card_id in card_ids:
            snap = cards[card_id]
            guard.validate(card_id, snap.version_number, snap.payload)

        try:
            for card_id in card_ids:
                check_cancelled(cancel_check, stage=f"bulk_apply:{card_id}")
                snap = cards[card_id]
                rollback_mgr.capture(card_id, snap.payload)
                merged = {**snap.payload, **patches[card_id]}
                apply_fn(card_id, merged)
                applied.append(card_id)
        except BaseException:
            rollback_mgr.rollback(restore_fn)
            raise

    return applied
