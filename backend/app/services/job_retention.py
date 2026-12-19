"""Retention загрузок: архивация неактивных задач и физическая каскадная чистка архива."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import ColumnElement, delete, func, select, update
from sqlalchemy.orm import Session
import structlog

from app.config import Settings
from app.models import ProcessingJob, ProcessingStageRun, SourceDocument

logger = structlog.get_logger(__name__)

# Активность этапа/документа обновляет их `updated_at`, но не строку задачи.
# Поэтому «последняя активность» загрузки = максимум по job + его документам + попыткам этапов.


def _latest_activity_subquery(dialect: str) -> ColumnElement[datetime]:
    """SQL-выражение «последняя активность»: `updated_at` задачи, документов и этапов."""
    stage_max = (
        select(func.max(ProcessingStageRun.updated_at))
        .where(ProcessingStageRun.processing_job_id == ProcessingJob.id)
        .correlate(ProcessingJob)
        .scalar_subquery()
    )
    document_max = (
        select(func.max(SourceDocument.updated_at))
        .where(SourceDocument.processing_job_id == ProcessingJob.id)
        .correlate(ProcessingJob)
        .scalar_subquery()
    )
    stage_col = func.coalesce(stage_max, ProcessingJob.updated_at)
    document_col = func.coalesce(document_max, ProcessingJob.updated_at)
    if dialect == "postgresql":
        return func.greatest(ProcessingJob.updated_at, stage_col, document_col)
    return func.max(ProcessingJob.updated_at, stage_col, document_col)


def _cutoff(now: datetime, days: int) -> datetime:
    return now - timedelta(days=days)


def archive_inactive_jobs(session: Session, settings: Settings, *, now: datetime | None = None) -> int:
    """Помечает `archived_at` задачи без активности дольше `job_archive_days` (0 — выключено)."""
    if settings.job_archive_days <= 0:
        return 0
    moment = now or datetime.now(UTC)
    cutoff = _cutoff(moment, settings.job_archive_days)
    latest = _latest_activity_subquery(session.get_bind().dialect.name)
    stmt = update(ProcessingJob).where(ProcessingJob.archived_at.is_(None), latest < cutoff).values(archived_at=moment)
    result = session.execute(stmt)
    archived = int(getattr(result, "rowcount", 0) or 0)
    if archived:
        session.commit()
        logger.info("jobs_archived", count=archived, cutoff=cutoff.isoformat())
    return archived


def purge_archived_jobs(session: Session, settings: Settings, *, now: datetime | None = None) -> int:
    """Физически удаляет задачи, пролежавшие в архиве дольше `job_purge_days` (0 — выключено).

    FK от `processing_jobs` объявлены `ON DELETE CASCADE`, поэтому исчезают документы,
    блоки, карточки, ревью, evidence, цены и т.п. Сначала собираем id, чтобы вернуть их
    для аудита и не зависеть от порядка удаления.
    """
    if settings.job_purge_days <= 0:
        return 0
    moment = now or datetime.now(UTC)
    cutoff = _cutoff(moment, settings.job_purge_days)
    ids = list(
        session.execute(
            select(ProcessingJob.id).where(ProcessingJob.archived_at.is_not(None), ProcessingJob.archived_at < cutoff)
        ).scalars()
    )
    if not ids:
        return 0
    session.execute(delete(ProcessingJob).where(ProcessingJob.id.in_(ids)))
    session.commit()
    logger.info("jobs_purged", count=len(ids), cutoff=cutoff.isoformat())
    return len(ids)


def restore_job(session: Session, job_id: UUID) -> bool:
    """Снимает `archived_at` у задачи. Возвращает True, если задача была в архиве."""
    job = session.get(ProcessingJob, job_id)
    if job is None or job.archived_at is None:
        return False
    job.archived_at = None
    session.commit()
    return True


def run_job_retention(session: Session, settings: Settings, *, now: datetime | None = None) -> dict[str, int]:
    """Полный проход retention: архивация неактивных, затем физическая чистка старого архива."""
    moment = now or datetime.now(UTC)
    archived = archive_inactive_jobs(session, settings, now=moment)
    purged = purge_archived_jobs(session, settings, now=moment)
    return {"archived": archived, "purged": purged}
