"""Маршруты внутренней административной панели диагностики обработки (Этап 5).

Доступ — заголовок `X-Admin-Token` (см. `stage5_deps.require_admin`); действия, меняющие состояние,
пишутся в журнал аудита и в outbox вместе с актором.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.v1.stage5_deps import audit, require_admin
from app.deps import get_sync_session
from app.errors import AppError, ErrorCategory
from app.models import (
    AIUsageRecord,
    DocumentBlock,
    DocumentPage,
    FieldEvidence,
    PriceObservation,
    ProcessingIssue,
    ProcessingJob,
    ProcessingStageRun,
    ProductCard,
    SourceDocument,
)
from app.schemas.enums import ProcessingOutcome, StageRunStatus, WorkflowStatus
from app.services.outbox import enqueue_outbox_event

router = APIRouter(prefix="/admin", tags=["admin"], dependencies=[Depends(require_admin)])


class AdminJobRow(BaseModel):
    """Строка списка задач."""

    id: UUID
    workflow_status: str
    processing_outcome: str
    external_user_id: str | None
    error_summary: str | None
    created_at: datetime | None
    updated_at: datetime | None


class StageRunOut(BaseModel):
    """Попытка этапа обработки."""

    id: UUID
    stage_name: str
    status: str
    attempt: int
    source_document_id: UUID | None
    page_id: UUID | None
    cache_hit: bool
    error_code: str | None
    error_message: str | None


class IssueOut(BaseModel):
    """ProcessingIssue изолированной области."""

    id: UUID
    scope_type: str
    severity: str
    code: str
    message: str
    retryable: bool
    source_document_id: UUID | None
    page_id: UUID | None
    document_block_id: UUID | None
    stage_run_id: UUID | None


class PageOut(BaseModel):
    """Страница/лист исходного документа."""

    id: UUID
    source_document_id: UUID
    page_number: int
    source_locator: str
    page_role: str | None
    processing_status: str


class BlockOut(BaseModel):
    """DocumentBlock с источником и маршрутом извлечения."""

    id: UUID
    source_document_id: UUID
    page_id: UUID | None
    block_family: str
    block_type: str
    source_locator: str
    extraction_route: str | None
    raw_content: str | None


class EvidenceOut(BaseModel):
    """FieldEvidence с происхождением и статусом привязки."""

    id: UUID
    target_field: str
    association_status: str
    source_type: str
    raw_value: str | None
    normalized_candidate: str | None
    source_locator: str | None
    extraction_route: str | None
    publisher_domain: str | None
    canonical_url: str | None
    linked_entity_id: UUID | None


class PriceOut(BaseModel):
    """PriceObservation с подтверждённостью scope."""

    id: UUID
    amount: Decimal | None
    currency_code: str | None
    price_qualifier: str | None
    price_basis: str | None
    scope_confirmed: bool
    raw_text: str | None
    source_locator: str | None
    linked_product_id: UUID | None
    linked_variant_id: UUID | None


class JobDetail(BaseModel):
    """Диагностика задачи: статусы, счётчики, этапы и проблемы."""

    job: AdminJobRow
    task_description: str | None
    counts: dict[str, int]
    ai_usage_calls: int
    stages: list[StageRunOut]
    issues: list[IssueOut]


class RestartRequest(BaseModel):
    """Адресный перезапуск неуспешных областей."""

    scope: Literal["failed", "stage", "page", "document"] = "failed"
    stage_run_id: UUID | None = None
    page_id: UUID | None = None
    source_document_id: UUID | None = None


class RestartedStage(BaseModel):
    """Новая попытка этапа, созданная перезапуском."""

    id: UUID
    stage_name: str
    attempt: int


class RestartResponse(BaseModel):
    """Результат перезапуска: новые попытки и событие outbox."""

    restarted: list[RestartedStage]
    outbox_event_id: UUID


def _job_or_404(session: Session, job_id: UUID) -> ProcessingJob:
    job = session.get(ProcessingJob, job_id)
    if job is None:
        raise AppError(
            code="JOB_NOT_FOUND",
            message="Задача не найдена.",
            category=ErrorCategory.BUSINESS_VALIDATION,
            http_status=404,
            retryable=False,
        )
    return job


def _job_row(job: ProcessingJob) -> AdminJobRow:
    return AdminJobRow(
        id=job.id,
        workflow_status=job.workflow_status,
        processing_outcome=job.processing_outcome,
        external_user_id=job.external_user_id,
        error_summary=job.error_summary,
        created_at=job.created_at,
        updated_at=job.updated_at,
    )


def _stage_out(run: ProcessingStageRun) -> StageRunOut:
    return StageRunOut(
        id=run.id,
        stage_name=run.stage_name,
        status=run.status,
        attempt=run.attempt,
        source_document_id=run.source_document_id,
        page_id=run.page_id,
        cache_hit=run.cache_hit,
        error_code=run.error_code,
        error_message=run.error_message,
    )


def _issue_out(issue: ProcessingIssue) -> IssueOut:
    return IssueOut(
        id=issue.id,
        scope_type=issue.scope_type,
        severity=issue.severity,
        code=issue.code,
        message=issue.message,
        retryable=issue.retryable,
        source_document_id=issue.source_document_id,
        page_id=issue.page_id,
        document_block_id=issue.document_block_id,
        stage_run_id=issue.stage_run_id,
    )


def _stage_runs(session: Session, job_id: UUID) -> list[ProcessingStageRun]:
    return list(
        session.execute(
            select(ProcessingStageRun)
            .where(ProcessingStageRun.processing_job_id == job_id)
            .order_by(ProcessingStageRun.created_at, ProcessingStageRun.stage_name, ProcessingStageRun.attempt)
        ).scalars()
    )


def _latest_attempts(runs: list[ProcessingStageRun]) -> list[ProcessingStageRun]:
    """Последняя попытка для каждой области (этап + документ + страница)."""
    latest: dict[tuple[str, str, str], ProcessingStageRun] = {}
    for run in runs:
        key = (run.stage_name, str(run.source_document_id), str(run.page_id))
        if key not in latest or run.attempt > latest[key].attempt:
            latest[key] = run
    return list(latest.values())


def _count(session: Session, model: Any, *conditions: Any) -> int:
    return int(session.execute(select(func.count()).select_from(model).where(*conditions)).scalar_one())


@router.get("/jobs", response_model=list[AdminJobRow])
def list_jobs(
    workflow_status: WorkflowStatus | None = None,
    processing_outcome: ProcessingOutcome | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    session: Session = Depends(get_sync_session),
) -> list[AdminJobRow]:
    """Список задач с фильтрами по независимым статусам workflow и результата обработки."""
    stmt = select(ProcessingJob)
    if workflow_status is not None:
        stmt = stmt.where(ProcessingJob.workflow_status == workflow_status.value)
    if processing_outcome is not None:
        stmt = stmt.where(ProcessingJob.processing_outcome == processing_outcome.value)
    rows = session.execute(stmt.order_by(ProcessingJob.created_at.desc(), ProcessingJob.id).limit(limit).offset(offset))
    return [_job_row(job) for job in rows.scalars()]


@router.get("/jobs/{job_id}", response_model=JobDetail)
def job_detail(job_id: UUID, session: Session = Depends(get_sync_session)) -> JobDetail:
    """Диагностика задачи: счётчики сущностей, этапы (все попытки) и проблемы."""
    job = _job_or_404(session, job_id)
    docs = select(SourceDocument.id).where(SourceDocument.processing_job_id == job_id)
    issues = session.execute(
        select(ProcessingIssue).where(ProcessingIssue.processing_job_id == job_id).order_by(ProcessingIssue.created_at)
    ).scalars()
    counts = {
        "documents": _count(session, SourceDocument, SourceDocument.processing_job_id == job_id),
        "pages": _count(session, DocumentPage, DocumentPage.source_document_id.in_(docs)),
        "blocks": _count(session, DocumentBlock, DocumentBlock.source_document_id.in_(docs)),
        "evidence": _count(session, FieldEvidence, FieldEvidence.processing_job_id == job_id),
        "prices": _count(session, PriceObservation, PriceObservation.processing_job_id == job_id),
        "issues": _count(session, ProcessingIssue, ProcessingIssue.processing_job_id == job_id),
        "cards": _count(session, ProductCard, ProductCard.processing_job_id == job_id, ProductCard.is_latest.is_(True)),
    }
    return JobDetail(
        job=_job_row(job),
        task_description=job.task_description,
        counts=counts,
        ai_usage_calls=_count(session, AIUsageRecord, AIUsageRecord.processing_job_id == job_id),
        stages=[_stage_out(run) for run in _stage_runs(session, job_id)],
        issues=[_issue_out(issue) for issue in issues],
    )


@router.get("/jobs/{job_id}/stages", response_model=list[StageRunOut])
def job_stages(job_id: UUID, session: Session = Depends(get_sync_session)) -> list[StageRunOut]:
    """Все попытки этапов задачи."""
    _job_or_404(session, job_id)
    return [_stage_out(run) for run in _stage_runs(session, job_id)]


@router.get("/jobs/{job_id}/issues", response_model=list[IssueOut])
def job_issues(
    job_id: UUID,
    severity: str | None = None,
    scope_type: str | None = None,
    session: Session = Depends(get_sync_session),
) -> list[IssueOut]:
    """ProcessingIssue задачи (фильтры по серьёзности и области)."""
    _job_or_404(session, job_id)
    stmt = select(ProcessingIssue).where(ProcessingIssue.processing_job_id == job_id)
    if severity:
        stmt = stmt.where(ProcessingIssue.severity == severity)
    if scope_type:
        stmt = stmt.where(ProcessingIssue.scope_type == scope_type)
    return [_issue_out(issue) for issue in session.execute(stmt.order_by(ProcessingIssue.created_at)).scalars()]


@router.get("/jobs/{job_id}/pages", response_model=list[PageOut])
def job_pages(
    job_id: UUID,
    processing_status: str | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    session: Session = Depends(get_sync_session),
) -> list[PageOut]:
    """Страницы/листы документов задачи."""
    _job_or_404(session, job_id)
    docs = select(SourceDocument.id).where(SourceDocument.processing_job_id == job_id)
    stmt = select(DocumentPage).where(DocumentPage.source_document_id.in_(docs))
    if processing_status:
        stmt = stmt.where(DocumentPage.processing_status == processing_status)
    rows = session.execute(
        stmt.order_by(DocumentPage.source_document_id, DocumentPage.page_number).limit(limit).offset(offset)
    ).scalars()
    return [
        PageOut(
            id=page.id,
            source_document_id=page.source_document_id,
            page_number=page.page_number,
            source_locator=page.source_locator,
            page_role=page.page_role,
            processing_status=page.processing_status,
        )
        for page in rows
    ]


@router.get("/jobs/{job_id}/blocks", response_model=list[BlockOut])
def job_blocks(
    job_id: UUID,
    page_id: UUID | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    session: Session = Depends(get_sync_session),
) -> list[BlockOut]:
    """DocumentBlock задачи (опционально — одной страницы)."""
    _job_or_404(session, job_id)
    docs = select(SourceDocument.id).where(SourceDocument.processing_job_id == job_id)
    stmt = select(DocumentBlock).where(DocumentBlock.source_document_id.in_(docs))
    if page_id is not None:
        stmt = stmt.where(DocumentBlock.page_id == page_id)
    rows = session.execute(
        stmt.order_by(DocumentBlock.page_id, DocumentBlock.reading_order, DocumentBlock.id).limit(limit).offset(offset)
    ).scalars()
    return [
        BlockOut(
            id=block.id,
            source_document_id=block.source_document_id,
            page_id=block.page_id,
            block_family=block.block_family,
            block_type=block.block_type,
            source_locator=block.source_locator,
            extraction_route=block.extraction_route,
            raw_content=block.raw_content,
        )
        for block in rows
    ]


@router.get("/jobs/{job_id}/evidence", response_model=list[EvidenceOut])
def job_evidence(
    job_id: UUID,
    target_field: str | None = None,
    association_status: str | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    session: Session = Depends(get_sync_session),
) -> list[EvidenceOut]:
    """FieldEvidence задачи с фильтрами по полю и статусу привязки."""
    _job_or_404(session, job_id)
    stmt = select(FieldEvidence).where(FieldEvidence.processing_job_id == job_id)
    if target_field:
        stmt = stmt.where(FieldEvidence.target_field == target_field)
    if association_status:
        stmt = stmt.where(FieldEvidence.association_status == association_status)
    rows = session.execute(stmt.order_by(FieldEvidence.created_at, FieldEvidence.id).limit(limit).offset(offset))
    return [
        EvidenceOut(
            id=ev.id,
            target_field=ev.target_field,
            association_status=ev.association_status,
            source_type=ev.source_type,
            raw_value=ev.raw_value,
            normalized_candidate=ev.normalized_candidate,
            source_locator=ev.source_locator,
            extraction_route=ev.extraction_route,
            publisher_domain=ev.publisher_domain,
            canonical_url=ev.canonical_url,
            linked_entity_id=ev.linked_entity_id,
        )
        for ev in rows.scalars()
    ]


@router.get("/jobs/{job_id}/prices", response_model=list[PriceOut])
def job_prices(
    job_id: UUID,
    scope_confirmed: bool | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    session: Session = Depends(get_sync_session),
) -> list[PriceOut]:
    """PriceObservation задачи (фильтр по подтверждённости scope)."""
    _job_or_404(session, job_id)
    stmt = select(PriceObservation).where(PriceObservation.processing_job_id == job_id)
    if scope_confirmed is not None:
        stmt = stmt.where(PriceObservation.scope_confirmed.is_(scope_confirmed))
    rows = session.execute(stmt.order_by(PriceObservation.created_at, PriceObservation.id).limit(limit).offset(offset))
    return [
        PriceOut(
            id=price.id,
            amount=price.amount,
            currency_code=price.currency_code,
            price_qualifier=price.price_qualifier,
            price_basis=price.price_basis,
            scope_confirmed=price.scope_confirmed,
            raw_text=price.raw_text,
            source_locator=price.source_locator,
            linked_product_id=price.linked_product_id,
            linked_variant_id=price.linked_variant_id,
        )
        for price in rows.scalars()
    ]


def _restart_targets(session: Session, job_id: UUID, body: RestartRequest) -> list[ProcessingStageRun]:
    """Неуспешные последние попытки в выбранной области; успешные этапы не перезапускаются."""
    latest = _latest_attempts(_stage_runs(session, job_id))
    failed = [run for run in latest if run.status == StageRunStatus.FAILED.value]
    if body.scope == "stage":
        if body.stage_run_id is None:
            raise _bad_scope("Для scope=stage укажите stage_run_id.")
        return [run for run in failed if run.id == body.stage_run_id]
    if body.scope == "page":
        if body.page_id is None:
            raise _bad_scope("Для scope=page укажите page_id.")
        return [run for run in failed if run.page_id == body.page_id]
    if body.scope == "document":
        if body.source_document_id is None:
            raise _bad_scope("Для scope=document укажите source_document_id.")
        return [run for run in failed if run.source_document_id == body.source_document_id]
    return failed


def _bad_scope(message: str) -> AppError:
    return AppError(
        code="RESTART_SCOPE_INVALID",
        message=message,
        category=ErrorCategory.BUSINESS_VALIDATION,
        http_status=422,
        retryable=False,
    )


@router.post("/jobs/{job_id}/restart", response_model=RestartResponse)
def restart_failed_scope(
    job_id: UUID,
    body: RestartRequest | None = None,
    session: Session = Depends(get_sync_session),
    actor: str = Depends(require_admin),
) -> RestartResponse:
    """Адресный перезапуск неуспешных областей: новая попытка этапа + событие outbox (успешное не трогаем)."""
    body = body or RestartRequest()
    job = _job_or_404(session, job_id)
    targets = _restart_targets(session, job_id, body)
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
    audit(actor, "restart_scope", job_id=str(job_id), scope=body.scope, stage_runs=len(created))
    return RestartResponse(
        restarted=[RestartedStage(id=run.id, stage_name=run.stage_name, attempt=run.attempt) for run in created],
        outbox_event_id=event.id,
    )
