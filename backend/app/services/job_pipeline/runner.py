"""Оркестратор этапов после `source_parse`: extract → structure → card_content."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.catalog_extraction import CatalogExtractionAgent
from app.agents.product_structuring import ProductStructuringAgent
from app.config import Settings
from app.models import DocumentBlock, ProcessingJob, SourceDocument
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

    max_cards = getattr(settings, "pipeline_max_cards", _DEFAULT_MAX_CARDS) or _DEFAULT_MAX_CARDS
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
            limit=max_cards,
            filename=document.original_filename,
        )
    rows = rows[:max_cards]
    extract_checkpoint: dict[str, Any] = {
        **dict(extract_run.checkpoint or {}),
        "evidence": result.evidence,
        "issues": len(extraction.issues),
        "rows": len(table_extraction.rows),
    }
    if vlm_rows:
        extract_checkpoint["vlm_rows"] = len(vlm_rows)
    finish_stage(
        extract_run,
        status=StageRunStatus.SUCCEEDED,
        checkpoint=extract_checkpoint,
    )
    commit_if_enabled(session, commit_progress)

    struct_run = start_stage(
        session, job_id=job_id, document_id=document_id, stage_name="product_structuring", input_fp=input_fp
    )
    commit_if_enabled(session, commit_progress)
    structured = ProductStructuringAgent().run(job_id, rows)
    result.products, result.variants = persist_catalog(session, structured=structured)
    finish_stage(
        struct_run,
        status=StageRunStatus.SUCCEEDED,
        checkpoint={
            "products": result.products,
            "variants": result.variants,
            "conflicts": len(structured.unresolved_conflicts),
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

    if result.cards > 0:
        job.workflow_status = WorkflowStatus.READY_FOR_REVIEW.value
        job.processing_outcome = ProcessingOutcome.COMPLETED.value
    commit_if_enabled(session, commit_progress)
    return result
