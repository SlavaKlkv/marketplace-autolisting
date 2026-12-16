"""Примитивы конкурентного выполнения и безопасного экранирования SQL LIKE."""

from __future__ import annotations

import asyncio
from collections.abc import Coroutine, Sequence
from typing import Any


async def gather_bounded[T](coros: Sequence[Coroutine[Any, Any, T]], limit: int = 8) -> list[T]:
    """Выполняет корутины параллельно с ограничением конкурентности, сохраняя порядок.

    При любом исключении (включая CancelledError) отменяет все запущенные задачи
    и закрывает незапущенные корутины, предотвращая утечки и RuntimeWarning.
    """
    if not coros:
        return []
    semaphore = asyncio.Semaphore(max(1, limit))

    async def _run(coro: Coroutine[Any, Any, T]) -> T:
        async with semaphore:
            return await coro

    tasks = [asyncio.create_task(_run(c)) for c in coros]
    try:
        return list(await asyncio.gather(*tasks))
    except BaseException:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        raise
    finally:
        for coro in coros:
            coro.close()


def escape_like(value: str) -> str:
    """Экранирует спецсимволы SQL LIKE (`\\`, `%`, `_`) для безопасного поиска по подстроке."""
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
