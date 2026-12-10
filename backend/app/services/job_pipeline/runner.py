"""Оркестратор этапов после `source_parse`: extract → structure → card_content."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.catalog_extraction import CatalogExtractionAgent
from app.agents.product_structuring import ProductStructuringAgent
from app.config import Settings
from app.models import DocumentBlock, ProcessingJob, Product, SourceDocument
from app.parsers.fingerprint import content_fingerprint
from app.schemas.enums import ProcessingOutcome, StageRunStatus, WorkflowStatus
from app.services.job_pipeline.cards import generate_cards_for_job
from app.services.job_pipeline.persistence import (
    blocks_as_dicts,
    persist_catalog,
    persist_evidence,
    synthetic_rows_from_pages,
)
from app.services.job_pipeline.stages import PipelineResult, commit_if_enabled, finish_stage, start_stage
from app.services.job_pipeline.vlm_extract import extract_rows_via_vlm

_DEFAULT_MAX_CARDS = 50


def continue_after_parse(
    session: Session,
    settings: Settings,
    *,
    job_id: UUID,
    document_id: UUID,
    content: bytes | None = None,
    commit_progress: bool = False,
) -> PipelineResult:
    """Готовит карточки после parse и оставляет job на ручной review."""
    result = PipelineResult()
    job = session.get(ProcessingJob, job_id)
    document = session.get(SourceDocument, document_id)
    if job is None or document is None:
        return result

    raw_max_cards = getattr(settings, "pipeline_max_cards", 0)
    max_cards = raw_max_cards if isinstance(raw_max_cards, int) and raw_max_cards >= 0 else _DEFAULT_MAX_CARDS
    blocks = list(
        session.execute(
            select(DocumentBlock)
            .where(DocumentBlock.source_document_id == document_id)
            .order_by(DocumentBlock.reading_order, DocumentBlock.created_at)
        ).scalars()
    )
    block_dicts = blocks_as_dicts(blocks)
    input_fp = content_fingerprint("pipeline", str(document_id), str(len(block_dicts)))

    extract_run = start_stage(
        session, job_id=job_id, document_id=document_id, stage_name="catalog_extract", input_fp=input_fp
    )
    commit_if_enabled(session, commit_progress)
    extract_agent = CatalogExtractionAgent()
    extraction = extract_agent.run(job_id, block_dicts)
    table_extraction, _ = extract_agent.extract_rows(block_dicts)
    result.evidence = persist_evidence(
        session, job_id=job_id, document_id=document_id, stage_run_id=extract_run.id, agent_result=extraction
    )

    rows = list(table_extraction.rows)
    vlm_rows: list[dict[str, Any]] = []
    if not rows:
        vlm_rows = extract_rows_via_vlm(
            session,
            settings,
            job_id=job_id,
            document=document,
            blocks=block_dicts,
            extract_run=extract_run,
            content=content,
            commit_progress=commit_progress,
        )
        rows = list(vlm_rows)
    if not rows:
        rows = synthetic_rows_from_pages(
            block_dicts,
            limit=max_cards if max_cards > 0 else 10_000,
            filename=document.original_filename,
        )
    if max_cards > 0:
        rows = rows[:max_cards]
    extract_checkpoint: dict[str, Any] = {
        **dict(extract_run.checkpoint or {}),
        "evidence": result.evidence,
        "issues": len(extraction.issues),
        "rows": len(table_extraction.rows),
    }
    if vlm_rows:
        extract_checkpoint["vlm_rows"] = len(vlm_rows)
    result.needs_vlm_resume = bool(extract_checkpoint.get("vlm_incomplete"))
    finish_stage(
        extract_run,
        status=StageRunStatus.SUCCEEDED,
        checkpoint=extract_checkpoint,
    )
    commit_if_enabled(session, commit_progress)

    prev_rows_count = int(extract_checkpoint.get("vlm_prev_rows_count") or 0)
    has_existing_products = (
        session.execute(select(Product.id).where(Product.processing_job_id == job_id).limit(1)).first() is not None
    )
    rows_to_structure = rows[prev_rows_count:] if (has_existing_products and prev_rows_count > 0) else rows

    struct_run = start_stage(
        session, job_id=job_id, document_id=document_id, stage_name="product_structuring", input_fp=input_fp
    )
    commit_if_enabled(session, commit_progress)
    if rows_to_structure:
        structured = ProductStructuringAgent().run(job_id, rows_to_structure)
        result.products, result.variants = persist_catalog(session, structured=structured)
        unresolved = len(structured.unresolved_conflicts)
    else:
        unresolved = 0
    finish_stage(
        struct_run,
        status=StageRunStatus.SUCCEEDED,
        checkpoint={
            "products": result.products,
            "variants": result.variants,
            "conflicts": unresolved,
        },
    )
    commit_if_enabled(session, commit_progress)

    result.cards = generate_cards_for_job(
        session,
        settings,
        job=job,
        document_id=document_id,
        input_fp=input_fp,
        max_cards=max_cards,
        commit_progress=commit_progress,
    )

    if result.cards > 0 or (not result.needs_vlm_resume and has_existing_products):
        job.workflow_status = WorkflowStatus.READY_FOR_REVIEW.value
        job.processing_outcome = ProcessingOutcome.COMPLETED.value
    elif not result.needs_vlm_resume:
        job.workflow_status = WorkflowStatus.DONE.value
        job.processing_outcome = ProcessingOutcome.COMPLETED_WITH_ERRORS.value
    commit_if_enabled(session, commit_progress)
    return result
