"""Логика адресного перезапуска неуспешных этапов обработки."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy.orm import Session

from app.api.v1.admin.schemas import RestartRequest
from app.errors import AppError, ErrorCategory
from app.models import ProcessingJob, ProcessingStageRun
from app.schemas.enums import ProcessingOutcome, StageRunStatus, WorkflowStatus
from app.services.outbox import enqueue_outbox_event
from app.services.stage_runs import latest_stage_attempts, load_stage_runs


def restart_scope_invalid(message: str) -> AppError:
    return AppError(
        code="RESTART_SCOPE_INVALID",
        message=message,
        category=ErrorCategory.BUSINESS_VALIDATION,
        http_status=422,
        retryable=False,
    )


def restart_targets(session: Session, job_id: UUID, body: RestartRequest) -> list[ProcessingStageRun]:
    """Неуспешные последние попытки в выбранной области; успешные этапы не перезапускаются."""
    latest = latest_stage_attempts(load_stage_runs(session, job_id))
    failed = [run for run in latest if run.status == StageRunStatus.FAILED.value]
    if body.scope == "stage":
        if body.stage_run_id is None:
            raise restart_scope_invalid("Для scope=stage укажите stage_run_id.")
        return [run for run in failed if run.id == body.stage_run_id]
    if body.scope == "page":
        if body.page_id is None:
            raise restart_scope_invalid("Для scope=page укажите page_id.")
        return [run for run in failed if run.page_id == body.page_id]
    if body.scope == "document":
        if body.source_document_id is None:
            raise restart_scope_invalid("Для scope=document укажите source_document_id.")
        return [run for run in failed if run.source_document_id == body.source_document_id]
    return failed


def execute_restart_scope(
    session: Session,
    job: ProcessingJob,
    body: RestartRequest,
    actor: str,
) -> tuple[list[ProcessingStageRun], UUID]:
    """Создать новые попытки этапов, обновить задачу и записать событие outbox."""
    job_id = job.id
    targets = restart_targets(session, job_id, body)
    if not targets:
        raise AppError(
            code="NOTHING_TO_RESTART",
            message="В выбранной области нет неуспешных этапов для перезапуска.",
            category=ErrorCategory.BUSINESS_VALIDATION,
            http_status=409,
            retryable=False,
        )
    created: list[ProcessingStageRun] = []
    for run in targets:
        new_run = ProcessingStageRun(
            processing_job_id=job_id,
            source_document_id=run.source_document_id,
            page_id=run.page_id,
            stage_name=run.stage_name,
            status=StageRunStatus.PENDING.value,
            attempt=run.attempt + 1,
            checkpoint={"restart_of": str(run.id), "restarted_by": actor},
            input_fingerprint=None,
            cache_hit=False,
        )
        session.add(new_run)
        created.append(new_run)
    session.flush()
    job.workflow_status = WorkflowStatus.PROCESSING.value
    job.processing_outcome = ProcessingOutcome.IN_PROGRESS.value
    attempts = ",".join(sorted(f"{run.id}:{run.attempt}" for run in created))
    event = enqueue_outbox_event(
        session,
        event_type="admin.restart_scope",
        idempotency_key=f"restart:{job_id}:{body.scope}:{attempts}",
        payload={
            "scope": body.scope,
            "requested_by": actor,
            "stage_run_ids": [str(run.id) for run in created],
        },
        processing_job_id=job_id,
    )
    session.commit()
    return created, event.id
