"""Unit-тесты для PostgreSQL advisory locks и ObservedCardGuard (OCC)."""

from __future__ import annotations

import pytest

from app.services.advisory_locks import AdvisoryLockBusyError, advisory_locks, close_lock_engines
from app.services.occ_guard import (
    CardVersionConflictError,
    CardVersionRequiredError,
    ObservedCardGuard,
    compute_card_etag,
    parse_if_match,
)


def test_advisory_locks_sqlite_blocks_concurrent_acquisition() -> None:
    """Повторный захват того же ресурса на SQLite выбрасывает AdvisoryLockBusyError (409)."""
    db_url = "sqlite:///:memory:"
    with advisory_locks(db_url, ["card-2", "card-1"], scope="publish"):
        with pytest.raises(AdvisoryLockBusyError) as exc_info:
            with advisory_locks(db_url, ["card-1"], scope="publish"):
                pass
        assert exc_info.value.http_status == 409
        assert exc_info.value.code == "resource_busy"

    # После выхода из контекста блокировка освобождается.
    with advisory_locks(db_url, ["card-1"], scope="publish"):
        pass
    close_lock_engines()


def test_observed_card_guard_validates_versions_and_detects_conflict() -> None:
    """ObservedCardGuard пропускает совпадающую версию и отклоняет устаревшую или отсутствующую."""
    preview_guard = ObservedCardGuard()
    etag = preview_guard.observe("c1", 3, {"title": "Lamp"})
    assert preview_guard.snapshot_versions() == {"c1": etag}

    apply_guard = ObservedCardGuard(expected_versions={"c1": etag})
    apply_guard.validate("c1", 3, {"title": "Lamp"})

    conflict_guard = ObservedCardGuard(expected_versions={"c1": etag})
    with pytest.raises(CardVersionConflictError) as exc_info:
        conflict_guard.validate("c1", 4, {"title": "Lamp v2"})
    assert exc_info.value.http_status == 409

    missing_guard = ObservedCardGuard(expected_versions={})
    with pytest.raises(CardVersionRequiredError) as req_exc:
        missing_guard.validate("c1", 3, {"title": "Lamp"})
    assert req_exc.value.http_status == 428


def test_parse_if_match_and_compute_etag() -> None:
    """parse_if_match очищает слабый ETag и кавычки; compute_card_etag детерминирован."""
    assert parse_if_match('W/"v2:abcdef"') == "v2:abcdef"
    assert parse_if_match('"v1:1234"') == "v1:1234"
    assert parse_if_match(None) is None
    assert compute_card_etag("c1", 1, {"a": 1, "b": 2}) == compute_card_etag("c1", 1, {"b": 2, "a": 1})
