"""Перезапуск неуспешных областей обработки."""

from __future__ import annotations

from uuid import UUID

from fastapi import Depends
from sqlalchemy.orm import Session

from app.api.v1.admin.restart import execute_restart_scope
from app.api.v1.admin.router import router
from app.api.v1.admin.schemas import RestartedStage, RestartRequest, RestartResponse
from app.api.v1.job_access import get_processing_job_or_404
from app.api.v1.stage5_deps import audit, require_admin
from app.deps import get_sync_session


@router.post("/jobs/{job_id}/restart", response_model=RestartResponse)
def restart_failed_scope(
    job_id: UUID,
    body: RestartRequest | None = None,
    session: Session = Depends(get_sync_session),
    actor: str = Depends(require_admin),
) -> RestartResponse:
    """Адресный перезапуск неуспешных областей: новая попытка этапа + событие outbox (успешное не трогаем)."""
    body = body or RestartRequest()
    job = get_processing_job_or_404(session, job_id)
    created, outbox_event_id = execute_restart_scope(session, job, body, actor)
    audit(actor, "restart_scope", job_id=str(job_id), scope=body.scope, stage_runs=len(created))
    return RestartResponse(
        restarted=[RestartedStage(id=run.id, stage_name=run.stage_name, attempt=run.attempt) for run in created],
        outbox_event_id=outbox_event_id,
    )
