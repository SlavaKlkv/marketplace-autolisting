"""Unit-тесты для gather_bounded и escape_like."""

from __future__ import annotations

import asyncio

import pytest

from app.utils.concurrency import escape_like, gather_bounded


@pytest.mark.asyncio
async def test_gather_bounded_preserves_order_and_limits_concurrency() -> None:
    """gather_bounded сохраняет исходный порядок результатов и соблюдает лимит конкурентности."""
    active = 0
    max_active = 0

    async def worker(idx: int) -> int:
        nonlocal active, max_active
        active += 1
        max_active = max(max_active, active)
        await asyncio.sleep(0.01 * (3 - (idx % 3)))
        active -= 1
        return idx * 10

    result = await gather_bounded([worker(i) for i in range(6)], limit=2)
    assert result == [0, 10, 20, 30, 40, 50]
    assert max_active <= 2


@pytest.mark.asyncio
async def test_gather_bounded_empty() -> None:
    """Пустая последовательность корутин возвращает пустой список."""
    assert await gather_bounded([]) == []


@pytest.mark.asyncio
async def test_gather_bounded_cancels_remaining_on_error() -> None:
    """При ошибке в одной корутине остальные отменяются без зависания."""
    cancelled = False

    async def failing() -> int:
        await asyncio.sleep(0.005)
        raise RuntimeError("boom")

    async def slow() -> int:
        nonlocal cancelled
        try:
            await asyncio.sleep(5)
        except asyncio.CancelledError:
            cancelled = True
            raise
        return 1

    with pytest.raises(RuntimeError, match="boom"):
        await gather_bounded([failing(), slow()], limit=2)

    assert cancelled is True


def test_escape_like_escapes_special_chars() -> None:
    """escape_like корректно экранирует обратный слэш, % и _."""
    assert escape_like(r"100%_test\path") == r"100\%\_test\\path"
    assert escape_like("plain") == "plain"
