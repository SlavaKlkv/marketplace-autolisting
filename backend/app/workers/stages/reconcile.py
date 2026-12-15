"""Согласование зависших этапов и восстановление после потери воркера."""

from __future__ import annotations

from collections import defaultdict
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import ProcessingJob, ProcessingStageRun, SourceDocument
from app.schemas.enums import ProcessingOutcome, StageRunStatus, WorkflowStatus
from app.services.job_finalize import enqueue_job_finalize_products
from app.services.outbox import enqueue_outbox_event
from app.workers.stages.helpers import (
    MISSING_UPLOAD_GRACE_MINUTES,
    STALE_GENERATION_MINUTES,
    _finalize_interrupted_job,
    _finish_document,
)
from app.workers.worker_db import get_worker_sync_session_factory


def _stage_runs_indexed_by_job_document(
    session: Session,
    job_ids: list[UUID],
) -> dict[tuple[UUID, UUID], list[ProcessingStageRun]]:
    if not job_ids:
        return {}
    rows = list(
        session.execute(
            select(ProcessingStageRun)
            .where(ProcessingStageRun.processing_job_id.in_(job_ids))
            .order_by(ProcessingStageRun.created_at.desc())
        ).scalars()
    )
    indexed: dict[tuple[UUID, UUID], list[ProcessingStageRun]] = defaultdict(list)
    for run in rows:
        if run.source_document_id is not None:
            indexed[(run.processing_job_id, run.source_document_id)].append(run)
    return dict(indexed)


def _stage_runs_by_job(session: Session, job_ids: list[UUID]) -> dict[UUID, list[ProcessingStageRun]]:
    if not job_ids:
        return {}
    rows = list(
        session.execute(select(ProcessingStageRun).where(ProcessingStageRun.processing_job_id.in_(job_ids))).scalars()
    )
    grouped: dict[UUID, list[ProcessingStageRun]] = defaultdict(list)
    for run in rows:
        grouped[run.processing_job_id].append(run)
    return dict(grouped)


def _documents_by_job(session: Session, job_ids: list[UUID]) -> dict[UUID, list[SourceDocument]]:
    if not job_ids:
        return {}
    rows = list(session.execute(select(SourceDocument).where(SourceDocument.processing_job_id.in_(job_ids))).scalars())
    grouped: dict[UUID, list[SourceDocument]] = defaultdict(list)
    for document in rows:
        grouped[document.processing_job_id].append(document)
    return dict(grouped)


def run_reconcile_stale_stage_runs() -> dict[str, str | int]:
    """Возобновляет осиротевшие документы после потери worker, сохраняя чекпоинты."""
    get_settings()
    _, session_factory = get_worker_sync_session_factory()
    cutoff = datetime.now(UTC) - timedelta(minutes=35)
    queued = 0
    completed = 0
    with session_factory() as session:
        jobs = list(
            session.execute(
                select(ProcessingJob).where(
                    ProcessingJob.workflow_status.in_(
                        [
                            WorkflowStatus.PROCESSING.value,
                            WorkflowStatus.RETRYING_FILES.value,
                        ]
                    )
                )
            ).scalars()
        )
        job_ids = [job.id for job in jobs]
        runs_by_job_doc = _stage_runs_indexed_by_job_document(session, job_ids)
        documents_by_job = _documents_by_job(session, job_ids)
        for job in jobs:
            snapshot = dict(job.settings_snapshot or {})
            round_number = int(snapshot.get("file_round") or 1)
            done = set(snapshot.get("round_done_documents") or [])
            if round_number == 1:
                done |= set(snapshot.get("finished_documents") or [])
            targets = set(snapshot.get("round_target_documents") or [])
            documents = documents_by_job.get(job.id, [])
            recovery_queued = set(snapshot.get("recovery_queued") or [])
            recovery_attempts = dict(snapshot.get("recovery_attempts") or {})
            for document in documents:
                doc_id = str(document.id)
                if doc_id in done or (round_number > 1 and doc_id not in targets):
                    continue
                runs = runs_by_job_doc.get((job.id, document.id), [])
                latest_at = max((run.updated_at for run in runs), default=document.created_at)
                if latest_at is not None and latest_at.tzinfo is None:
                    latest_at = latest_at.replace(tzinfo=UTC)
                structuring_done = any(
                    run.stage_name == "product_structuring" and run.status == StageRunStatus.SUCCEEDED.value
                    for run in runs
                )
                active_statuses = {StageRunStatus.RUNNING.value, StageRunStatus.PAUSED.value}
                stage_busy = any(run.status in active_statuses for run in runs)
                if round_number == 1 and structuring_done and not stage_busy:
                    _finish_document(
                        session, job_id=job.id, document_id=document.id, failed=False, round_number=round_number
                    )
                    recovery_queued.discard(doc_id)
                    completed += 1
                    continue
                if document.scan_status != "CLEAN" or latest_at is None or latest_at > cutoff:
                    continue
                attempt_key = f"{round_number}:{doc_id}"
                attempts = int(recovery_attempts.get(attempt_key) or 0)
                if doc_id in recovery_queued and attempts >= 2:
                    _finish_document(
                        session, job_id=job.id, document_id=document.id, failed=True, round_number=round_number
                    )
                    recovery_queued.discard(doc_id)
                    completed += 1
                    continue
                for run in runs:
                    if run.status == StageRunStatus.RUNNING.value:
                        run.status = StageRunStatus.FAILED.value
                        run.finished_at = datetime.now(UTC)
                        run.error_code = "WORKER_LOST"
                        run.checkpoint = {**(run.checkpoint or {}), "vlm_incomplete": True}
                enqueue_outbox_event(
                    session,
                    event_type="document.retry_processing",
                    idempotency_key=f"document.recover:{job.id}:{document.id}:{round_number}:{attempts + 1}",
                    payload={
                        "processing_job_id": str(job.id),
                        "source_document_id": doc_id,
                        "storage_key": document.storage_key,
                        "round_number": round_number,
                    },
                    processing_job_id=job.id,
                )
                recovery_queued.add(doc_id)
                recovery_attempts[attempt_key] = attempts + 1
                queued += 1
            if recovery_queued:
                refreshed = session.get(ProcessingJob, job.id)
                if refreshed is None:
                    continue
                current = dict(refreshed.settings_snapshot or {})
                if int(current.get("file_round") or 1) != round_number:
                    continue
                current["recovery_queued"] = sorted(recovery_queued)
                current["recovery_attempts"] = recovery_attempts
                refreshed.settings_snapshot = current
                session.commit()
            current = dict(job.settings_snapshot or {})
            finished = set(current.get("finished_documents") or []) | set(current.get("round_done_documents") or [])
            expected = int(current.get("expected_files") or 1)
            # Ждём не «возраст задачи», а паузу после последнего принятого файла:
            # иначе при expected=5 и 4 загруженных зависание тянется десятки минут.
            last_doc_at = max((document.created_at for document in documents), default=None)
            if last_doc_at is not None and last_doc_at.tzinfo is None:
                last_doc_at = last_doc_at.replace(tzinfo=UTC)
            missing_grace_cutoff = datetime.now(UTC) - timedelta(minutes=MISSING_UPLOAD_GRACE_MINUTES)
            if (
                round_number == 1
                and job.workflow_status == WorkflowStatus.PROCESSING.value
                and last_doc_at is not None
                and last_doc_at <= missing_grace_cutoff
                and len(documents) < expected
                and len(finished) == len(documents)
            ):
                current["missing_uploads"] = expected - len(documents)
                current["expected_files"] = len(documents)
                current["uploads_complete"] = True
                job.settings_snapshot = current
                if documents:
                    job.workflow_status = WorkflowStatus.MATCHING.value
                    enqueue_job_finalize_products(session, job)
                else:
                    job.workflow_status = WorkflowStatus.FAILED.value
                    job.processing_outcome = ProcessingOutcome.FAILED.value
                    job.error_summary = "Не удалось получить ни одного файла."
                session.commit()

        stale_gen_cutoff = datetime.now(UTC) - timedelta(minutes=STALE_GENERATION_MINUTES)
        stalled_jobs = list(
            session.execute(
                select(ProcessingJob).where(
                    ProcessingJob.workflow_status.in_(
                        [
                            WorkflowStatus.GENERATING_CARDS.value,
                            WorkflowStatus.MATCHING.value,
                        ]
                    )
                )
            ).scalars()
        )
        stalled_runs = _stage_runs_by_job(session, [job.id for job in stalled_jobs])
        for stalled_job in stalled_jobs:
            runs = stalled_runs.get(stalled_job.id, [])
            timestamps = [stalled_job.updated_at] + [r.updated_at for r in runs if r.updated_at is not None]
            latest_activity = max(
                (ts.replace(tzinfo=UTC) if ts.tzinfo is None else ts for ts in timestamps if ts is not None),
                default=None,
            )
            if latest_activity is None or latest_activity > stale_gen_cutoff:
                continue
            for run in runs:
                if run.status == StageRunStatus.RUNNING.value:
                    run.status = StageRunStatus.FAILED.value
                    run.finished_at = datetime.now(UTC)
                    run.error_code = "STALLED_NO_PROGRESS"
            _finalize_interrupted_job(
                session,
                job=stalled_job,
                reason_code="STALLED_NO_PROGRESS",
                reason_message="Генерация остановилась без прогресса; готовые карточки переведены на проверку.",
            )
            completed += 1
        return {"status": "checked", "queued": queued, "completed": completed}
