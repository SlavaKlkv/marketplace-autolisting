"""Страницы, блоки, evidence, цены, этапы и проблемы задачи."""

from __future__ import annotations

from uuid import UUID

from fastapi import Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.admin import queries
from app.api.v1.admin.router import router
from app.api.v1.admin.schemas import (
    BlockOut,
    EvidenceOut,
    IssueOut,
    PageOut,
    PriceOut,
    StageRunOut,
    issue_out,
    stage_out,
)
from app.api.v1.job_access import get_processing_job_or_404
from app.deps import get_sync_session
from app.models import DocumentBlock, DocumentPage, FieldEvidence, PriceObservation, ProcessingIssue
from app.services.stage_runs import load_stage_runs


@router.get("/jobs/{job_id}/stages", response_model=list[StageRunOut])
def job_stages(job_id: UUID, session: Session = Depends(get_sync_session)) -> list[StageRunOut]:
    """Все попытки этапов задачи."""
    get_processing_job_or_404(session, job_id)
    return [stage_out(run) for run in load_stage_runs(session, job_id)]


@router.get("/jobs/{job_id}/issues", response_model=list[IssueOut])
def job_issues(
    job_id: UUID,
    severity: str | None = None,
    scope_type: str | None = None,
    session: Session = Depends(get_sync_session),
) -> list[IssueOut]:
    """ProcessingIssue задачи (фильтры по серьёзности и области)."""
    get_processing_job_or_404(session, job_id)
    stmt = select(ProcessingIssue).where(ProcessingIssue.processing_job_id == job_id)
    if severity:
        stmt = stmt.where(ProcessingIssue.severity == severity)
    if scope_type:
        stmt = stmt.where(ProcessingIssue.scope_type == scope_type)
    return [issue_out(issue) for issue in session.execute(stmt.order_by(ProcessingIssue.created_at)).scalars()]


@router.get("/jobs/{job_id}/pages", response_model=list[PageOut])
def job_pages(
    job_id: UUID,
    processing_status: str | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    session: Session = Depends(get_sync_session),
) -> list[PageOut]:
    """Страницы/листы документов задачи."""
    get_processing_job_or_404(session, job_id)
    docs = queries.source_document_ids_select(job_id)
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
    get_processing_job_or_404(session, job_id)
    docs = queries.source_document_ids_select(job_id)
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
    get_processing_job_or_404(session, job_id)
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
    get_processing_job_or_404(session, job_id)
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
