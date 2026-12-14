"""Unit-тесты для Preview -> Diff -> Apply с OCC, advisory locks и откатом."""

from __future__ import annotations

import pytest

from app.services.bulk_preview import CardSnapshot, apply_bulk_changes, build_bulk_preview
from app.services.cancellation import OperationCancelledError
from app.services.occ_guard import CardVersionConflictError


def test_bulk_preview_and_apply_happy_path() -> None:
    """Preview строит diff и expected_versions, Apply применяет изменения."""
    store = {
        "c1": CardSnapshot(
            "c1", 1, {"title": "Lamp", "price": "10", "currency": "USD", "description": "LED", "images": ["a.jpg"]}
        ),
        "c2": CardSnapshot(
            "c2", 2, {"title": "Chair", "price": "50", "currency": "USD", "description": "Wood", "images": ["b.jpg"]}
        ),
    }
    patches = {"c1": {"price": "12"}, "c2": {"title": "Oak Chair"}}

    preview = build_bulk_preview(store, patches)
    assert preview.has_blocking_errors is False
    assert set(preview.expected_versions.keys()) == {"c1", "c2"}
    assert preview.items[0].diffs[0].field == "price"

    updated: dict[str, dict[str, object]] = {}
    applied = apply_bulk_changes(
        store,
        patches,
        preview.expected_versions,
        database_url="sqlite:///:memory:",
        apply_fn=lambda cid, payload: updated.__setitem__(cid, payload),
        restore_fn=lambda cid, payload: updated.__setitem__(cid, payload),
    )
    assert applied == ["c1", "c2"]
    assert updated["c1"]["price"] == "12"
    assert updated["c2"]["title"] == "Oak Chair"


def test_bulk_apply_rejects_stale_version_and_rolls_back_on_cancel() -> None:
    """Устаревшая версия даёт 409, а отмена посередине откатывает уже изменённые карточки."""
    store = {
        "c1": CardSnapshot("c1", 1, {"title": "Old1", "price": "10", "currency": "USD"}),
        "c2": CardSnapshot("c2", 1, {"title": "Old2", "price": "20", "currency": "USD"}),
    }
    patches = {"c1": {"title": "New1"}, "c2": {"title": "New2"}}
    preview = build_bulk_preview(store, patches, require_images=False)

    # Конкурентное изменение c1 -> 409 Conflict
    store["c1"] = CardSnapshot("c1", 2, {"title": "Concurrent", "price": "10", "currency": "USD"})
    with pytest.raises(CardVersionConflictError):
        apply_bulk_changes(
            store,
            patches,
            preview.expected_versions,
            database_url="sqlite:///:memory:",
            apply_fn=lambda cid, payload: None,
            restore_fn=lambda cid, payload: None,
        )

    # Перестраиваем preview и симулируем отмену перед второй карточкой -> c1 откатывается
    preview2 = build_bulk_preview(store, patches, require_images=False)
    live_state = {cid: dict(snap.payload) for cid, snap in store.items()}
    calls = 0

    def cancel_on_second() -> bool:
        nonlocal calls
        calls += 1
        return calls >= 2

    with pytest.raises(OperationCancelledError):
        apply_bulk_changes(
            store,
            patches,
            preview2.expected_versions,
            database_url="sqlite:///:memory:",
            apply_fn=lambda cid, payload: live_state.__setitem__(cid, payload),
            restore_fn=lambda cid, payload: live_state.__setitem__(cid, payload),
            cancel_check=cancel_on_second,
        )
    assert live_state["c1"]["title"] == "Concurrent"
    assert live_state["c2"]["title"] == "Old2"
