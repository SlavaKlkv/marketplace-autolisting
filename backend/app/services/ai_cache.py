"""AI Result Cache с проверкой области доступа и срока действия."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy.orm import Session

from app.models import AIResultCacheEntry


class AIResultCache:
    """Чтение/запись кеша структурированных ответов моделей."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def get(
        self,
        *,
        cache_key: str,
        access_scope: str,
        processing_job_id: UUID | None = None,
    ) -> dict[str, Any] | None:
        """Возвращает payload только при валидном scope и сроке."""
        entry = self._session.query(AIResultCacheEntry).filter(AIResultCacheEntry.cache_key == cache_key).one_or_none()
        if entry is None or not entry.is_valid:
            return None
        if entry.access_scope != access_scope:
            return None
        if processing_job_id is not None and entry.processing_job_id not in {None, processing_job_id}:
            return None
        if entry.expires_at is not None and entry.expires_at < datetime.now(UTC):
            return None
        return dict(entry.payload)

    def put(
        self,
        *,
        cache_key: str,
        access_scope: str,
        model_id: str,
        prompt_fingerprint: str,
        input_fingerprint: str,
        payload: dict[str, Any],
        processing_job_id: UUID | None = None,
        expires_at: datetime | None = None,
    ) -> AIResultCacheEntry:
        """Сохраняет или обновляет запись кеша."""
        entry = self._session.query(AIResultCacheEntry).filter(AIResultCacheEntry.cache_key == cache_key).one_or_none()
        if entry is None:
            entry = AIResultCacheEntry(
                cache_key=cache_key,
                access_scope=access_scope,
                model_id=model_id,
                prompt_fingerprint=prompt_fingerprint,
                input_fingerprint=input_fingerprint,
                payload=payload,
                processing_job_id=processing_job_id,
                expires_at=expires_at,
                is_valid=True,
            )
            self._session.add(entry)
        else:
            entry.access_scope = access_scope
            entry.model_id = model_id
            entry.prompt_fingerprint = prompt_fingerprint
            entry.input_fingerprint = input_fingerprint
            entry.payload = payload
            entry.processing_job_id = processing_job_id
            entry.expires_at = expires_at
            entry.is_valid = True
        self._session.flush()
        return entry
