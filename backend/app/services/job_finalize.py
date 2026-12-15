"""Постановка единой финализации задачи (сопоставление → карточки)."""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.models import OutboxEvent, ProcessingJob
from app.services.outbox import enqueue_outbox_event


def _finished_fingerprint(job: ProcessingJob) -> str:
    finished = sorted(str(value) for value in (job.settings_snapshot or {}).get("finished_documents") or [])
    return ",".join(finished)


def enqueue_job_finalize_products(session: Session, job: ProcessingJob) -> OutboxEvent:
    """Ставит `job.finalize_products` с уникальным ключом на каждую попытку.

    Фиксированный `job.finalize_products:{job_id}` блокировал повтор после новых файлов:
    outbox возвращал уже PUBLISHED событие, Celery-задача не ставилась, а статус
    оставался MATCHING без карточек и без сообщения в чате.
    """
    snapshot = dict(job.settings_snapshot or {})
    generation = int(snapshot.get("finalize_generation") or 0) + 1
    snapshot["finalize_generation"] = generation
    snapshot["finalize_for_finished"] = _finished_fingerprint(job)
    job.settings_snapshot = snapshot
    return enqueue_outbox_event(
        session,
        event_type="job.finalize_products",
        idempotency_key=f"job.finalize_products:{job.id}:{generation}",
        payload={"processing_job_id": str(job.id)},
        processing_job_id=job.id,
    )


def maybe_enqueue_finalize_if_matching(session: Session, job: ProcessingJob) -> OutboxEvent | None:
    """Если задача в MATCHING и для текущего набора файлов ещё не ставили finalize."""
    from app.schemas.enums import WorkflowStatus

    if job.workflow_status != WorkflowStatus.MATCHING.value:
        return None
    snapshot = dict(job.settings_snapshot or {})
    fingerprint = _finished_fingerprint(job)
    if snapshot.get("finalize_for_finished") == fingerprint and fingerprint:
        return None
    return enqueue_job_finalize_products(session, job)
