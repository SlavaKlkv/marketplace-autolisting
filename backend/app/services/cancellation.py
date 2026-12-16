"""Кооперативная отмена Celery-задач через Redis-флаг и детерминированный откат массовых операций."""

from __future__ import annotations

from collections.abc import Callable
import copy
from dataclasses import dataclass, field
from typing import Any

from app.errors import AppError, ErrorCategory

CancelCheck = Callable[[], bool]


class OperationCancelledError(AppError):
    """Операция кооперативно отменена пользователем или администратором."""

    def __init__(self, stage: str, job_id: str | None = None) -> None:
        super().__init__(
            code="operation_cancelled",
            message=f"Операция отменена на этапе '{stage}'.",
            category=ErrorCategory.BUSINESS_VALIDATION,
            http_status=409,
            retryable=False,
        )
        self.stage = stage
        self.job_id = job_id


class OperationPausedError(AppError):
    """Операция кооперативно поставлена на паузу пользователем."""

    def __init__(self, stage: str, job_id: str | None = None) -> None:
        super().__init__(
            code="operation_paused",
            message=f"Операция поставлена на паузу на этапе '{stage}'.",
            category=ErrorCategory.BUSINESS_VALIDATION,
            http_status=409,
            retryable=False,
        )
        self.stage = stage
        self.job_id = job_id


class OperationStoppedError(AppError):
    """Операция кооперативно остановлена с сохранением уже полученного результата."""

    def __init__(self, stage: str, job_id: str | None = None) -> None:
        super().__init__(
            code="operation_stopped",
            message=f"Операция остановлена на этапе '{stage}'.",
            category=ErrorCategory.BUSINESS_VALIDATION,
            http_status=409,
            retryable=False,
        )
        self.stage = stage
        self.job_id = job_id


def check_cancelled(cancel_check: CancelCheck | None, stage: str, *, job_id: str | None = None) -> None:
    """Проверяет флаг отмены и выбрасывает OperationCancelledError при запросе остановки."""
    if cancel_check is not None and cancel_check():
        raise OperationCancelledError(stage=stage, job_id=job_id)


class RedisCancellationRegistry:
    """Хранилище флагов отмены Celery-задач в Redis (`job:{id}:cancel`) с in-memory fallback."""

    def __init__(self, redis_client: Any | None = None, *, ttl_seconds: int = 3600) -> None:
        self._redis = redis_client
        self._ttl_seconds = max(60, ttl_seconds)
        self._memory_flags: set[str] = set()

    @staticmethod
    def key_for(job_id: str) -> str:
        return f"job:{job_id}:cancel"

    @staticmethod
    def pause_key_for(job_id: str) -> str:
        return f"job:{job_id}:pause"

    @staticmethod
    def stop_key_for(job_id: str) -> str:
        return f"job:{job_id}:stop"

    def _set_flag(self, key: str) -> None:
        if self._redis is not None:
            try:
                self._redis.set(key, "1", ex=self._ttl_seconds)
                return
            except Exception:  # noqa: BLE001
                pass
        self._memory_flags.add(key)

    def _clear_flag(self, key: str) -> None:
        if self._redis is not None:
            try:
                self._redis.delete(key)
                return
            except Exception:  # noqa: BLE001
                pass
        self._memory_flags.discard(key)

    def _has_flag(self, key: str) -> bool:
        if self._redis is not None:
            try:
                return bool(self._redis.exists(key))
            except Exception:  # noqa: BLE001
                return key in self._memory_flags
        return key in self._memory_flags

    def request_cancel(self, job_id: str) -> None:
        """Выставляет флаг отмены для задачи."""
        self._set_flag(self.key_for(job_id))

    def clear_cancel(self, job_id: str) -> None:
        """Сбрасывает флаг отмены (например, при перезапуске задачи)."""
        self._clear_flag(self.key_for(job_id))

    def is_cancelled(self, job_id: str) -> bool:
        """Возвращает True, если для задачи запрошена отмена."""
        return self._has_flag(self.key_for(job_id))

    def request_pause(self, job_id: str) -> None:
        """Выставляет флаг паузы для задачи."""
        self._set_flag(self.pause_key_for(job_id))

    def clear_pause(self, job_id: str) -> None:
        """Сбрасывает флаг паузы (при возобновлении задачи)."""
        self._clear_flag(self.pause_key_for(job_id))

    def is_paused(self, job_id: str) -> bool:
        """Возвращает True, если для задачи запрошена пауза."""
        return self._has_flag(self.pause_key_for(job_id))

    def request_stop(self, job_id: str) -> None:
        """Выставляет флаг мягкой полной остановки с сохранением уже созданных карточек."""
        self._set_flag(self.stop_key_for(job_id))

    def clear_stop(self, job_id: str) -> None:
        """Сбрасывает флаг остановки."""
        self._clear_flag(self.stop_key_for(job_id))

    def is_stopped(self, job_id: str) -> bool:
        """Возвращает True, если для задачи запрошена остановка."""
        return self._has_flag(self.stop_key_for(job_id))

    def clear_all(self, job_id: str) -> None:
        """Сбрасывает все управляющие флаги задачи (cancel, pause, stop)."""
        self.clear_cancel(job_id)
        self.clear_pause(job_id)
        self.clear_stop(job_id)

    def check_control_flags(self, job_id: str, stage: str) -> None:
        """Проверяет управляющие флаги задачи по приоритету: cancel → stop → pause."""
        if self.is_cancelled(job_id):
            raise OperationCancelledError(stage=stage, job_id=job_id)
        if self.is_stopped(job_id):
            raise OperationStoppedError(stage=stage, job_id=job_id)
        if self.is_paused(job_id):
            raise OperationPausedError(stage=stage, job_id=job_id)

    def make_cancel_check(self, job_id: str) -> CancelCheck:
        """Создаёт замыкание CancelCheck для проброса в пайплайн/парсер/батч."""
        return lambda: self.is_cancelled(job_id)


_default_memory_registry = RedisCancellationRegistry(redis_client=None)
_redis_registry: RedisCancellationRegistry | None = None
_redis_registry_url: str | None = None


def get_cancellation_registry(redis_url: str | None = None) -> RedisCancellationRegistry:
    """Возвращает RedisCancellationRegistry (с безопасным fallback на in-memory при недоступном Redis)."""
    global _redis_registry, _redis_registry_url
    if not redis_url:
        return _default_memory_registry
    try:
        from app.services.redis_client import get_redis_client

        if _redis_registry is None or _redis_registry_url != redis_url:
            client = get_redis_client(redis_url, socket_connect_timeout=0.5, socket_timeout=0.5)
            _redis_registry = RedisCancellationRegistry(redis_client=client)
            _redis_registry_url = redis_url
        return _redis_registry
    except Exception:  # noqa: BLE001
        return _default_memory_registry


@dataclass
class BulkRollbackManager[S]:
    """Снимок состояния и детерминированный LIFO-откат для массовых операций над карточками."""

    _snapshots: list[tuple[str, S]] = field(default_factory=list)
    _seen: set[str] = field(default_factory=set)

    def capture(self, entity_id: str, state: S) -> None:
        """Фиксирует исходное состояние сущности до первого изменения в рамках батча."""
        if entity_id in self._seen:
            return
        self._seen.add(entity_id)
        self._snapshots.append((entity_id, copy.deepcopy(state)))

    def rollback(self, restore_fn: Callable[[str, S], None]) -> list[str]:
        """Откатывает все затронутые сущности в обратном порядке и возвращает список откаченных ID."""
        rolled_back: list[str] = []
        for entity_id, snapshot in reversed(self._snapshots):
            restore_fn(entity_id, snapshot)
            rolled_back.append(entity_id)
        self._snapshots.clear()
        self._seen.clear()
        return rolled_back
