"""Оркестратор этапов после `source_parse`: extract → structure → card_content."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.catalog_extraction import CatalogExtractionAgent
from app.agents.header_mapper import infer_header_mapping
from app.agents.product_structuring import ProductStructuringAgent
from app.agents.text_extractor import extract_rows_from_text_blocks
from app.config import Settings
from app.logging_config import get_logger
from app.models import DocumentBlock, ProcessingJob, ProcessingStageRun, Product, SourceDocument
from app.parsers.fingerprint import content_fingerprint
from app.providers.text_router import ProviderCycleExhausted
from app.schemas.enums import ProcessingOutcome, StageRunStatus, WorkflowStatus
from app.services.job_pipeline.card_source_linking import link_evidence_to_products
from app.services.job_pipeline.cards import build_text_provider, generate_cards_for_job
from app.services.job_pipeline.embedded_media import attach_embedded_images
from app.services.job_pipeline.field_governance import (
    analyze_job_anomalies,
    persist_price_observations,
)
from app.services.job_pipeline.matching import match_and_merge_job_products
from app.services.job_pipeline.media_reconcile import (
    filename_sku_from_original_name,
    find_catalog_product_for_image_filename,
)
from app.services.job_pipeline.persistence import (
    attach_source_image_media,
    blocks_as_dicts,
    blocks_have_readable_text,
    persist_catalog,
    persist_evidence,
    should_skip_filename_synthetic,
    synthetic_rows_from_pages,
)
from app.services.job_pipeline.row_segmentation import segment_table_rows
from app.services.job_pipeline.stages import PipelineResult, commit_if_enabled, finish_stage, start_stage
from app.services.job_pipeline.vlm_extract import extract_rows_via_vlm
from app.services.job_pipeline.web_enrichment import run_web_enrichment_for_job
from app.services.localization import detect_language
from app.services.quality.persist import build_quality_report

_DEFAULT_MAX_CARDS = 50
logger = get_logger(__name__)


def continue_after_parse(
    session: Session,
    settings: Settings,
    *,
    job_id: UUID,
    document_id: UUID,
    content: bytes | None = None,
    commit_progress: bool = False,
    generate_cards: bool = True,
) -> PipelineResult:
    """Готовит карточки после parse и оставляет job на ручной review."""
    result = PipelineResult()
    job = session.get(ProcessingJob, job_id)
    document = session.get(SourceDocument, document_id)
    if job is None or document is None:
        logger.warning(
            "pipeline_skipped_missing_entity",
            job_id=str(job_id),
            document_id=str(document_id),
            job_found=job is not None,
            document_found=document is not None,
        )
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
    text_provider = build_text_provider(settings)
    header_mapping = infer_header_mapping(
        block_dicts,
        provider=text_provider,
        known_lookup=extract_agent.known_headers,
    )
    resolved_mapping = header_mapping or None
    extraction = extract_agent.run(job_id, block_dicts, header_mapping=resolved_mapping)
    table_extraction, _ = extract_agent.extract_rows(block_dicts, header_mapping=resolved_mapping)
    result.evidence = persist_evidence(
        session, job_id=job_id, document_id=document_id, stage_run_id=extract_run.id, agent_result=extraction
    )

    segmented = segment_table_rows(
        table_extraction.rows,
        table_extraction.locators,
        blocks=block_dicts,
    )
    rows = list(segmented.product_rows)
    table_rows_count = len(table_extraction.rows)
    if segmented.skipped_by_role:
        logger.info(
            "pipeline_sheet_rows_segmented",
            job_id=str(job_id),
            document_id=str(document_id),
            product_rows=len(rows),
            skipped_by_role=segmented.skipped_by_role,
            variant_rows=len(segmented.variant_rows),
            component_rows=len(segmented.component_rows),
        )
    if rows:
        if not document.source_language:
            sample_text = " ".join(str(r.get("title") or r.get("description") or "") for r in rows[:10]).strip()
            if sample_text:
                document.source_language = detect_language(sample_text)
        if not document.detected_source_role:
            has_price = any("price" in r for r in rows[:10])
            has_sku = any(r.get("source_product_code") or r.get("model_code") for r in rows[:10])
            if has_price and has_sku:
                document.detected_source_role = "PRICE_LIST"
                if not document.source_role:
                    document.source_role = "PRICE_LIST"
            elif has_sku:
                document.detected_source_role = "PRODUCT_CATALOG"
                if not document.source_role:
                    document.source_role = "PRODUCT_CATALOG"
    vlm_rows: list[dict[str, Any]] = []
    synthetic_rows_count = 0
    text_failure: ProviderCycleExhausted | None = None
    if not rows:
        rows = extract_agent.extract_labeled_rows(block_dicts, header_mapping=resolved_mapping)
    if not rows:
        try:
            rows = extract_rows_from_text_blocks(
                block_dicts,
                provider=text_provider,
                max_items=max_cards if max_cards > 0 else 50,
            )
        except ProviderCycleExhausted as exc:
            text_failure = exc
            rows = []
    sku_media_target = None
    filename_sku: str | None = None
    doc_mime = document.detected_mime_type or document.declared_mime_type or ""
    if doc_mime.lower().startswith("image/"):
        filename_sku = filename_sku_from_original_name(document.original_filename)
        if settings.product_match_enabled:
            sku_media_target = find_catalog_product_for_image_filename(
                session,
                job_id=job_id,
                filename=document.original_filename,
            )
        if sku_media_target is not None:
            # Каталог уже знает этот SKU — фото только media, без отдельного товара/VLM-карточки.
            rows = []
            logger.info(
                "pipeline_skip_image_product_sku_filename",
                job_id=str(job_id),
                document_id=str(document_id),
                filename=document.original_filename,
                target_product_id=str(sku_media_target.id),
                target_sku=sku_media_target.source_product_code,
            )
    if not rows and sku_media_target is None:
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
        # Image-документ: помечаем origin; имя с артикулом — канонический SKU.
        if doc_mime.lower().startswith("image/") and rows:
            for row in rows:
                if not isinstance(row, dict):
                    continue
                row["_origin_image_document_id"] = str(document_id)
                if filename_sku:
                    row["source_product_code"] = filename_sku
                    row["_filename_sku"] = filename_sku
    if not rows and text_failure is not None and blocks_have_readable_text(block_dicts):
        finish_stage(
            extract_run,
            status=StageRunStatus.FAILED,
            checkpoint={**dict(extract_run.checkpoint or {}), "text_extraction": "provider_cycle_exhausted"},
            error=str(text_failure),
        )
        commit_if_enabled(session, commit_progress)
        raise text_failure
    skipped_filename_synthetic = False
    if not rows:
        if sku_media_target is not None:
            skipped_filename_synthetic = True
        elif should_skip_filename_synthetic(
            mime_type=doc_mime,
            blocks=block_dicts,
            filename=document.original_filename,
        ):
            skipped_filename_synthetic = True
            logger.info(
                "pipeline_skip_filename_synthetic",
                job_id=str(job_id),
                document_id=str(document_id),
                filename=document.original_filename,
                mime_type=doc_mime,
            )
        elif (
            doc_mime.lower().startswith("image/")
            and filename_sku is None
            and "vlm_rows" in dict(extract_run.checkpoint or {})
        ):
            # VLM отработал и ничего не нашёл — не изобретаем IMG0001 из stem вроде ru_ar.png.
            skipped_filename_synthetic = True
            logger.info(
                "pipeline_skip_synthetic_after_empty_vlm",
                job_id=str(job_id),
                document_id=str(document_id),
                filename=document.original_filename,
            )
        else:
            rows = synthetic_rows_from_pages(
                block_dicts,
                limit=max_cards if max_cards > 0 else 10_000,
                filename=document.original_filename,
            )
            synthetic_rows_count = len(rows)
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
    if skipped_filename_synthetic:
        extract_checkpoint["synthetic_skipped"] = "standalone_image"
    result.needs_vlm_resume = bool(extract_checkpoint.get("vlm_incomplete"))
    finish_stage(
        extract_run,
        status=StageRunStatus.SUCCEEDED,
        checkpoint=extract_checkpoint,
    )
    commit_if_enabled(session, commit_progress)
    logger.info(
        "pipeline_catalog_extract_completed",
        job_id=str(job_id),
        document_id=str(document_id),
        blocks_count=len(block_dicts),
        table_rows=table_rows_count,
        vlm_rows=len(vlm_rows),
        synthetic_rows=synthetic_rows_count,
        selected_rows=len(rows),
        needs_vlm_resume=result.needs_vlm_resume,
    )

    prev_rows_count = int(extract_checkpoint.get("vlm_prev_rows_count") or 0)
    previous_structuring_succeeded = (
        session.execute(
            select(ProcessingStageRun.id)
            .where(
                ProcessingStageRun.processing_job_id == job_id,
                ProcessingStageRun.source_document_id == document_id,
                ProcessingStageRun.stage_name == "product_structuring",
                ProcessingStageRun.status == StageRunStatus.SUCCEEDED.value,
            )
            .limit(1)
        ).first()
        is not None
    )
    has_existing_products = (
        session.execute(select(Product.id).where(Product.processing_job_id == job_id).limit(1)).first() is not None
    )
    rows_to_structure = rows[prev_rows_count:] if previous_structuring_succeeded and prev_rows_count > 0 else rows

    struct_run = start_stage(
        session, job_id=job_id, document_id=document_id, stage_name="product_structuring", input_fp=input_fp
    )
    commit_if_enabled(session, commit_progress)
    created_product_ids: list[UUID] = []
    structuring_conflicts: list[dict[str, Any]] = []
    if rows_to_structure:
        structured = ProductStructuringAgent().run(job_id, rows_to_structure)
        result.products, result.variants = persist_catalog(session, structured=structured)
        created_product_ids = [contract.id for contract in structured.products]
        structuring_conflicts = list(structured.unresolved_conflicts)
        unresolved = len(structuring_conflicts)
        created_products = (
            list(session.execute(select(Product).where(Product.id.in_(created_product_ids))).scalars())
            if created_product_ids
            else []
        )
        if doc_mime.lower().startswith("image/") and created_products:
            for product in created_products:
                meta = dict(product.source_metadata_raw or {})
                meta["origin_image_document_id"] = str(document_id)
                if filename_sku:
                    product.source_product_code = filename_sku
                    meta["filename_sku"] = filename_sku
                product.source_metadata_raw = meta
            session.flush()
        persist_price_observations(
            session,
            job_id=job_id,
            document_id=document_id,
            rows=rows_to_structure,
            products=created_products,
        )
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
    logger.info(
        "pipeline_product_structuring_completed",
        job_id=str(job_id),
        products=result.products,
        variants=result.variants,
        conflicts=unresolved,
    )

    media_target_ids = created_product_ids or None
    if not media_target_ids and sku_media_target is not None:
        media_target_ids = [sku_media_target.id]
    attach_source_image_media(
        session,
        job_id=job_id,
        document=document,
        blocks=block_dicts,
        target_product_ids=media_target_ids,
    )
    vlm_image_regions = (
        dict(extract_run.checkpoint.get("vlm_image_regions") or {}) if isinstance(extract_run.checkpoint, dict) else {}
    )
    attach_embedded_images(
        session,
        settings,
        document=document,
        content=content,
        new_product_ids=created_product_ids,
        vlm_image_regions=vlm_image_regions or None,
    )
    if not generate_cards:
        commit_if_enabled(session, commit_progress)
        return result

    match_run = start_stage(
        session, job_id=job_id, document_id=document_id, stage_name="product_matching", input_fp=input_fp
    )
    commit_if_enabled(session, commit_progress)
    if settings.product_match_enabled:
        match_summary = match_and_merge_job_products(
            session, job_id=job_id, new_product_ids=created_product_ids, provider=text_provider
        )
        finish_stage(
            match_run,
            status=StageRunStatus.SUCCEEDED,
            checkpoint={"auto_merged": match_summary.auto_merged, "conflicts": match_summary.conflicts},
        )
    else:
        finish_stage(
            match_run,
            status=StageRunStatus.SKIPPED,
            checkpoint={"reason": "product_match_disabled"},
        )
    # Привязываем evidence к товарам по строкам/группам, чтобы источники карточки
    # показывались только для её документации, а не для всех файлов задачи.
    link_evidence_to_products(session, job_id=job_id)
    analyze_job_anomalies(
        session,
        job_id=job_id,
        document_id=document_id,
        stage_run_id=match_run.id,
        conflicts=structuring_conflicts,
    )
    commit_if_enabled(session, commit_progress)
    run_web_enrichment_for_job(
        session,
        settings,
        job=job,
        document_id=document_id,
        input_fp=input_fp,
        commit_progress=commit_progress,
    )
    result.cards = generate_cards_for_job(
        session,
        settings,
        job=job,
        document_id=document_id,
        input_fp=input_fp,
        max_cards=max_cards,
        commit_progress=commit_progress,
    )
    build_quality_report(session, job_id)

    if job.workflow_status == WorkflowStatus.AWAITING_AI_DECISION.value:
        pass
    elif result.cards > 0 or (not result.needs_vlm_resume and has_existing_products):
        job.workflow_status = WorkflowStatus.READY_FOR_REVIEW.value
        job.processing_outcome = ProcessingOutcome.COMPLETED.value
    elif not result.needs_vlm_resume:
        job.workflow_status = WorkflowStatus.DONE.value
        job.processing_outcome = ProcessingOutcome.COMPLETED_WITH_ERRORS.value
    commit_if_enabled(session, commit_progress)
    logger.info(
        "pipeline_completed",
        job_id=str(job_id),
        cards=result.cards,
        workflow_status=job.workflow_status,
        processing_outcome=job.processing_outcome,
    )
    return result
