"""Согласование зависших этапов и восстановление после потери воркера."""

from __future__ import annotations

from collections import defaultdict
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import ProcessingJob, ProcessingStageRun, SourceDocument
from app.schemas.enums import ProcessingOutcome, StageRunStatus, WorkflowStatus
from app.services.job_finalize import enqueue_job_finalize_products
from app.services.job_pipeline.stages import STALE_GENERATION_MINUTES
from app.services.outbox import enqueue_outbox_event
from app.workers.stages.helpers import (
    JOB_MAX_WALL_MINUTES,
    MISSING_UPLOAD_GRACE_MINUTES,
    UPLOAD_DEADLINE_MINUTES,
    WAITING_DEADLINE_MINUTES,
    WORKER_LOST_MINUTES,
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


def _as_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value


def _deadline_minutes(configured: int, fallback: int) -> int:
    """Порог из `Settings` (env), иначе константа модуля."""
    return max(int(configured or 0), 1) if configured else fallback


def _close_expired_jobs(session: Session, *, now: datetime) -> int:
    """Закрывает задачи, вышедшие за дедлайн: сутки на всю обработку и ожидание загрузки/пользователя.

    Иначе зависший процесс (клиент не догрузил файл, воркер умер, пользователь
    не вернулся) оставляет job в активном статусе навсегда.
    """
    closed = 0
    settings = get_settings()
    wall_cutoff = now - timedelta(minutes=_deadline_minutes(settings.job_max_wall_seconds // 60, JOB_MAX_WALL_MINUTES))
    upload_cutoff = now - timedelta(
        minutes=_deadline_minutes(settings.job_upload_deadline_minutes, UPLOAD_DEADLINE_MINUTES)
    )
    waiting_cutoff = now - timedelta(
        minutes=_deadline_minutes(settings.job_waiting_deadline_minutes, WAITING_DEADLINE_MINUTES)
    )

    active = list(
        session.execute(
            select(ProcessingJob).where(
                ProcessingJob.workflow_status.notin_(
                    [
                        WorkflowStatus.DONE.value,
                        WorkflowStatus.FAILED.value,
                        WorkflowStatus.CANCELLED.value,
                        WorkflowStatus.READY_FOR_REVIEW.value,
                        WorkflowStatus.PARTIALLY_APPROVED.value,
                        WorkflowStatus.APPROVED.value,
                    ]
                )
            )
        ).scalars()
    )
    for job in active:
        created_at = _as_utc(job.created_at)
        status = job.workflow_status
        if created_at is None:
            continue
        if created_at <= wall_cutoff:
            _finalize_interrupted_job(
                session,
                job=job,
                reason_code="JOB_DEADLINE_EXCEEDED",
                reason_message="Превышен срок обработки задачи (сутки); готовые карточки переведены на проверку.",
            )
            closed += 1
            continue
        if (
            status in {WorkflowStatus.SCANNING.value, WorkflowStatus.AWAITING_UPLOAD.value}
            and created_at <= upload_cutoff
        ):
            # Клиент не завершил загрузку: задача не должна ждать «призрачные» файлы вечно.
            from app.services.job_uploads import confirm_job_uploads

            confirm_job_uploads(session, job)
            if job.workflow_status in {WorkflowStatus.SCANNING.value, WorkflowStatus.AWAITING_UPLOAD.value}:
                # Файлы уже пришли — запускаем сопоставление; иначе загрузка не подтверждена —
                # закрываем задачу, чтобы она не ждала «призрачный» файл.
                snapshot = dict(job.settings_snapshot or {})
                finished = set(snapshot.get("finished_documents") or [])
                round_done = set(snapshot.get("round_done_documents") or []) | finished
                actual = int(snapshot.get("expected_files") or 0)
                if actual > 0 and len(round_done) >= actual:
                    job.workflow_status = WorkflowStatus.MATCHING.value
                    enqueue_job_finalize_products(session, job)
                else:
                    job.workflow_status = WorkflowStatus.FAILED.value
                    job.processing_outcome = ProcessingOutcome.FAILED.value
                    job.error_summary = "Загрузка не завершена в отведённое время."
            session.commit()
            closed += 1
            continue
        if (
            status in {WorkflowStatus.AWAITING_AI_DECISION.value, WorkflowStatus.PAUSED.value}
            and created_at <= waiting_cutoff
        ):
            _finalize_interrupted_job(
                session,
                job=job,
                reason_code="WAITING_DEADLINE_EXCEEDED",
                reason_message=(
                    "Задача слишком долго ожидала решения пользователя; готовые карточки переведены на проверку."
                ),
            )
            closed += 1
    return closed


def _fail_running_runs(runs: list[ProcessingStageRun], *, error_code: str, vlm_incomplete: bool) -> None:
    """Помечает RUNNING-раны FAILED с кодом ошибки (и флагом незавершённого VLM)."""
    for run in runs:
        if run.status == StageRunStatus.RUNNING.value:
            run.status = StageRunStatus.FAILED.value
            run.finished_at = datetime.now(UTC)
            run.error_code = error_code
            if vlm_incomplete:
                run.checkpoint = {**(run.checkpoint or {}), "vlm_incomplete": True}


def _try_finish_structured_round1(
    session: Session,
    *,
    job: ProcessingJob,
    document: SourceDocument,
    runs: list[ProcessingStageRun],
    round_number: int,
) -> bool:
    """Для round 1: если структурирование уже успешно и нет активных стадий — закрыть документ."""
    if round_number != 1:
        return False
    structuring_done = any(
        run.stage_name == "product_structuring" and run.status == StageRunStatus.SUCCEEDED.value for run in runs
    )
    active_statuses = {StageRunStatus.RUNNING.value, StageRunStatus.PAUSED.value}
    stage_busy = any(run.status in active_statuses for run in runs)
    if not (structuring_done and not stage_busy):
        return False
    _finish_document(session, job_id=job.id, document_id=document.id, failed=False, round_number=round_number)
    return True


def _requeue_lost_document(
    session: Session,
    *,
    job: ProcessingJob,
    document: SourceDocument,
    runs: list[ProcessingStageRun],
    round_number: int,
    doc_id: str,
    attempts: int,
    recovery_queued: set[str],
    recovery_attempts: dict[str, Any],
) -> None:
    """Перезапускает осиротевший документ после потери воркера."""
    _fail_running_runs(runs, error_code="WORKER_LOST", vlm_incomplete=True)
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
    recovery_attempts[f"{round_number}:{doc_id}"] = attempts + 1


def _reconcile_job_documents(
    session: Session,
    *,
    job: ProcessingJob,
    documents: list[SourceDocument],
    runs_by_job_doc: dict[tuple[UUID, UUID], list[ProcessingStageRun]],
    cutoff: datetime,
    round_number: int,
    done: set[str],
    targets: set[str],
    recovery_queued: set[str],
    recovery_attempts: dict[str, Any],
) -> tuple[int, int]:
    """Проходит по документам задачи: закрывает завершённые и перезапускает зависшие.

    Возвращает `(completed, queued)`.
    """
    completed = 0
    queued = 0
    for document in documents:
        doc_id = str(document.id)
        if doc_id in done or (round_number > 1 and doc_id not in targets):
            continue
        runs = runs_by_job_doc.get((job.id, document.id), [])
        latest_at = max((run.updated_at for run in runs), default=document.created_at)
        if latest_at is not None and latest_at.tzinfo is None:
            latest_at = latest_at.replace(tzinfo=UTC)
        if _try_finish_structured_round1(session, job=job, document=document, runs=runs, round_number=round_number):
            recovery_queued.discard(doc_id)
            completed += 1
            continue
        if document.scan_status != "CLEAN" or latest_at is None or latest_at > cutoff:
            continue
        attempts = int(recovery_attempts.get(f"{round_number}:{doc_id}") or 0)
        if doc_id in recovery_queued and attempts >= 2:
            _finish_document(session, job_id=job.id, document_id=document.id, failed=True, round_number=round_number)
            recovery_queued.discard(doc_id)
            completed += 1
            continue
        _requeue_lost_document(
            session,
            job=job,
            document=document,
            runs=runs,
            round_number=round_number,
            doc_id=doc_id,
            attempts=attempts,
            recovery_queued=recovery_queued,
            recovery_attempts=recovery_attempts,
        )
        queued += 1
    return completed, queued


def _persist_recovery_state(
    session: Session,
    job: ProcessingJob,
    *,
    round_number: int,
    recovery_queued: set[str],
    recovery_attempts: dict[str, Any],
) -> None:
    """Сохраняет recovery_queued/recovery_attempts в snapshot задачи (если раунд не сменился)."""
    if not recovery_queued:
        return
    refreshed = session.get(ProcessingJob, job.id)
    if refreshed is None:
        return
    current = dict(refreshed.settings_snapshot or {})
    if int(current.get("file_round") or 1) != round_number:
        return
    current["recovery_queued"] = sorted(recovery_queued)
    current["recovery_attempts"] = recovery_attempts
    refreshed.settings_snapshot = current
    session.commit()


def _handle_missing_uploads(
    session: Session,
    *,
    job: ProcessingJob,
    documents: list[SourceDocument],
    round_number: int,
) -> None:
    """Закрывает задачу, если часть ожидаемых файлов так и не была загружена."""
    current = dict(job.settings_snapshot or {})
    finished = set(current.get("finished_documents") or []) | set(current.get("round_done_documents") or [])
    expected = int(current.get("expected_files") or 1)
    # Ждём не «возраст задачи», а паузу после последнего принятого файла:
    # иначе при expected=5 и 4 загруженных зависание тянется десятки минут.
    last_doc_at = max((document.created_at for document in documents), default=None)
    if last_doc_at is not None and last_doc_at.tzinfo is None:
        last_doc_at = last_doc_at.replace(tzinfo=UTC)
    missing_grace_cutoff = datetime.now(UTC) - timedelta(minutes=MISSING_UPLOAD_GRACE_MINUTES)
    if not (
        round_number == 1
        and job.workflow_status == WorkflowStatus.PROCESSING.value
        and last_doc_at is not None
        and last_doc_at <= missing_grace_cutoff
        and len(documents) < expected
        and len(finished) == len(documents)
    ):
        return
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


def _finalize_stalled_generations(session: Session) -> int:
    """Закрывает задачи генерации, которые давно не подавали признаков прогресса."""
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
    completed = 0
    for stalled_job in stalled_jobs:
        runs = stalled_runs.get(stalled_job.id, [])
        timestamps = [stalled_job.updated_at] + [r.updated_at for r in runs if r.updated_at is not None]
        latest_activity = max(
            (ts.replace(tzinfo=UTC) if ts.tzinfo is None else ts for ts in timestamps if ts is not None),
            default=None,
        )
        if latest_activity is None or latest_activity > stale_gen_cutoff:
            continue
        _fail_running_runs(runs, error_code="STALLED_NO_PROGRESS", vlm_incomplete=False)
        _finalize_interrupted_job(
            session,
            job=stalled_job,
            reason_code="STALLED_NO_PROGRESS",
            reason_message="Генерация остановилась без прогресса; готовые карточки переведены на проверку.",
        )
        completed += 1
    return completed


def run_reconcile_stale_stage_runs() -> dict[str, str | int]:
    """Возобновляет осиротевшие документы после потери worker, сохраняя чекпоинты."""
    get_settings()
    _, session_factory = get_worker_sync_session_factory()
    now = datetime.now(UTC)
    cutoff = now - timedelta(minutes=_deadline_minutes(get_settings().job_worker_lost_minutes, WORKER_LOST_MINUTES))
    queued = 0
    completed = 0
    with session_factory() as session:
        closed_count = _close_expired_jobs(session, now=now)
        completed += closed_count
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
            job_completed, job_queued = _reconcile_job_documents(
                session,
                job=job,
                documents=documents,
                runs_by_job_doc=runs_by_job_doc,
                cutoff=cutoff,
                round_number=round_number,
                done=done,
                targets=targets,
                recovery_queued=recovery_queued,
                recovery_attempts=recovery_attempts,
            )
            completed += job_completed
            queued += job_queued
            _persist_recovery_state(
                session,
                job,
                round_number=round_number,
                recovery_queued=recovery_queued,
                recovery_attempts=recovery_attempts,
            )
            _handle_missing_uploads(session, job=job, documents=documents, round_number=round_number)
        completed += _finalize_stalled_generations(session)
        return {"status": "checked", "queued": queued, "completed": completed, "deadlines": closed_count}
