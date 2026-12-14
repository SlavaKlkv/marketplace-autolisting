"""Unit-тесты для кооперативной отмены через Redis и детерминированного отката батчей."""

from __future__ import annotations

import pytest

from app.services.cancellation import (
    BulkRollbackManager,
    OperationCancelledError,
    RedisCancellationRegistry,
    check_cancelled,
)


def test_redis_cancellation_registry_memory_fallback_and_check() -> None:
    """Реестр выставляет, проверяет и очищает флаг отмены; check_cancelled бросает 409."""
    registry = RedisCancellationRegistry(redis_client=None)
    check = registry.make_cancel_check("job-1")

    check_cancelled(check, stage="parsing", job_id="job-1")
    registry.request_cancel("job-1")
    assert registry.is_cancelled("job-1") is True

    with pytest.raises(OperationCancelledError) as exc_info:
        check_cancelled(check, stage="enrichment", job_id="job-1")
    assert exc_info.value.http_status == 409
    assert exc_info.value.stage == "enrichment"

    registry.clear_cancel("job-1")
    assert registry.is_cancelled("job-1") is False


def test_bulk_rollback_manager_restores_in_reverse_order() -> None:
    """BulkRollbackManager откатывает изменённые карточки в LIFO-порядке при сбое."""
    store = {"c1": {"title": "Old 1"}, "c2": {"title": "Old 2"}}
    manager: BulkRollbackManager[dict[str, str]] = BulkRollbackManager()

    manager.capture("c1", store["c1"])
    store["c1"]["title"] = "New 1"
    manager.capture("c2", store["c2"])
    store["c2"]["title"] = "New 2"

    restored_ids = manager.rollback(lambda cid, snap: store.__setitem__(cid, snap))
    assert restored_ids == ["c2", "c1"]
    assert store == {"c1": {"title": "Old 1"}, "c2": {"title": "Old 2"}}
