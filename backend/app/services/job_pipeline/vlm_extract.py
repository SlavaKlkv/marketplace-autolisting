"""Извлечение товаров из сканированных PDF-страниц и изображений через OpenRouter VLM."""

from __future__ import annotations

from collections.abc import Iterator
from decimal import Decimal
import time
from typing import Any
from uuid import UUID

from sqlalchemy.orm import Session

from app.config import Settings
from app.errors import AppError
from app.models import ProcessingStageRun, SourceDocument
from app.parsers.fingerprint import content_fingerprint
from app.providers.vlm import OpenRouterVisionProvider, iter_pdf_pages_jpeg
from app.services.ai_budget import AIBudgetService
from app.services.job_pipeline.stages import commit_if_enabled, record_pipeline_issue
from app.services.s3 import S3StorageService


def vlm_call_cost(model: str) -> Decimal:
    """Оценка стоимости одного VLM-вызова для резервирования бюджета."""
    return Decimal("0") if ":free" in model else Decimal("0.01")


def _collect_vlm_targets(
    blocks: list[dict[str, Any]],
    *,
    text_threshold: int,
) -> tuple[list[tuple[int, str]], list[dict[str, Any]]]:
    pdf_pages: list[tuple[int, str]] = []
    image_blocks: list[dict[str, Any]] = []
    for index, block in enumerate(blocks):
        btype = block.get("block_type")
        if btype == "pdf_page":
            raw_text = str(block.get("raw_content") or "").strip()
            if len(raw_text) < text_threshold:
                meta = block.get("metadata") or {}
                page_no = int(meta.get("page_number") or (index + 1))
                pdf_pages.append((page_no, str(block.get("source_locator") or f"page={page_no}")))
        elif btype == "image":
            image_blocks.append(block)
    return pdf_pages, image_blocks


def _load_source_bytes(
    session: Session,
    settings: Settings,
    *,
    job_id: UUID,
    document: SourceDocument,
    stage_run_id: UUID,
    content: bytes | None,
) -> bytes | None:
    if content is not None:
        return content
    try:
        return S3StorageService(settings).get_object_bytes(
            bucket=settings.s3_quarantine_bucket,
            key=document.storage_key,
            version_id=document.verified_object_version_id,
        )
    except Exception as exc:  # noqa: BLE001
        record_pipeline_issue(
            session,
            job_id=job_id,
            document_id=document.id,
            stage_run_id=stage_run_id,
            scope_type="document",
            code="VLM_SOURCE_UNAVAILABLE",
            message=f"Не удалось получить исходный файл для VLM: {exc}",
        )
        return None


def _update_vlm_checkpoint(
    session: Session,
    extract_run: ProcessingStageRun,
    *,
    items_done: int,
    items_total: int,
    vlm_rows: int,
    commit_progress: bool,
) -> None:
    extract_run.checkpoint = {
        **dict(extract_run.checkpoint or {}),
        "items_done": items_done,
        "items_total": items_total,
        "vlm_rows": vlm_rows,
    }
    commit_if_enabled(session, commit_progress)


def extract_rows_via_vlm(
    session: Session,
    settings: Settings,
    *,
    job_id: UUID,
    document: SourceDocument,
    blocks: list[dict[str, Any]],
    extract_run: ProcessingStageRun,
    content: bytes | None,
    commit_progress: bool = False,
) -> list[dict[str, Any]]:
    """Извлекает товары через OpenRouter VLM для сканов PDF (без текстового слоя) и изображений."""
    stage_run_id = extract_run.id
    api_key = settings.openrouter_api_key.strip()
    if not api_key:
        return []

    text_threshold = getattr(settings, "ocr_native_char_threshold", 200)
    pdf_pages, image_blocks = _collect_vlm_targets(blocks, text_threshold=text_threshold)
    if not pdf_pages and not image_blocks:
        return []

    raw_bytes = _load_source_bytes(
        session,
        settings,
        job_id=job_id,
        document=document,
        stage_run_id=stage_run_id,
        content=content,
    )
    if raw_bytes is None:
        return []

    budget = AIBudgetService(session)
    call_cost = vlm_call_cost(settings.vlm_primary_model)
    target_iter: Iterator[tuple[int | None, bytes, str, str]]

    if pdf_pages:
        total_targets = len(pdf_pages)
        locator_by_page = dict(pdf_pages)
        pdf_bytes = raw_bytes

        def _iter_pdf_targets() -> Iterator[tuple[int | None, bytes, str, str]]:
            try:
                for page_no, img_bytes in iter_pdf_pages_jpeg(
                    pdf_bytes,
                    page_numbers=[page_no for page_no, _ in pdf_pages],
                ):
                    if img_bytes:
                        yield page_no, img_bytes, "image/jpeg", locator_by_page.get(page_no, f"page={page_no}")
            except Exception as exc:  # noqa: BLE001
                record_pipeline_issue(
                    session,
                    job_id=job_id,
                    document_id=document.id,
                    stage_run_id=stage_run_id,
                    scope_type="document",
                    code="VLM_PDF_RENDER_FAILED",
                    message=f"Не удалось отрендерить страницы PDF для VLM: {exc}",
                )

        target_iter = _iter_pdf_targets()
    else:
        mime = document.detected_mime_type or document.declared_mime_type or "image/jpeg"
        locator = str(image_blocks[0].get("source_locator") or f"{document.original_filename}:image:0")
        total_targets = 1
        target_iter = iter([(None, raw_bytes, mime, locator)])

    vlm = OpenRouterVisionProvider(
        api_key=api_key,
        primary_model=settings.vlm_primary_model,
        fallback_model=settings.vlm_fallback_model,
        url=settings.openrouter_chat_completions_url,
        timeout_seconds=settings.vlm_request_timeout_seconds,
    )

    extracted_rows: list[dict[str, Any]] = []
    if total_targets > 0:
        _update_vlm_checkpoint(
            session,
            extract_run,
            items_done=0,
            items_total=total_targets,
            vlm_rows=0,
            commit_progress=commit_progress,
        )

    started_at = time.monotonic()
    consecutive_failures = 0
    processed_pages = 0

    try:
        for idx, (target_page_no, img_bytes, mime, locator) in enumerate(target_iter, start=1):
            elapsed = time.monotonic() - started_at
            if elapsed >= settings.vlm_stage_max_seconds:
                record_pipeline_issue(
                    session,
                    job_id=job_id,
                    document_id=document.id,
                    stage_run_id=stage_run_id,
                    scope_type="document",
                    code="VLM_TIME_BUDGET_EXCEEDED",
                    message=(
                        f"Превышен лимит времени VLM ({settings.vlm_stage_max_seconds} с); "
                        f"обработано {processed_pages} из {total_targets}."
                    ),
                    retryable=True,
                    details={
                        "processed_pages": processed_pages,
                        "total_pages": total_targets,
                        "elapsed_seconds": round(elapsed, 2),
                    },
                )
                _update_vlm_checkpoint(
                    session,
                    extract_run,
                    items_done=processed_pages,
                    items_total=total_targets,
                    vlm_rows=len(extracted_rows),
                    commit_progress=commit_progress,
                )
                break

            try:
                budget.reserve(
                    processing_job_id=job_id,
                    provider=vlm.provider_name,
                    model_id=settings.vlm_primary_model,
                    operation="vlm_catalog_extract",
                    amount=call_cost,
                    currency_code=settings.ai_budget_currency,
                    request_fingerprint=content_fingerprint("vlm", str(document.id), locator),
                )
            except AppError as exc:
                record_pipeline_issue(
                    session,
                    job_id=job_id,
                    document_id=document.id,
                    stage_run_id=stage_run_id,
                    scope_type="document",
                    code=exc.code,
                    message=exc.message,
                    retryable=exc.retryable,
                )
                _update_vlm_checkpoint(
                    session,
                    extract_run,
                    items_done=idx,
                    items_total=total_targets,
                    vlm_rows=len(extracted_rows),
                    commit_progress=commit_progress,
                )
                break

            try:
                products = vlm.extract_products_from_image(
                    img_bytes,
                    mime_type=mime,
                    filename=document.original_filename,
                    page_number=target_page_no,
                )
                extracted_rows.extend(products)
                consecutive_failures = 0
            except Exception as exc:  # noqa: BLE001
                consecutive_failures += 1
                record_pipeline_issue(
                    session,
                    job_id=job_id,
                    document_id=document.id,
                    stage_run_id=stage_run_id,
                    scope_type="page",
                    code="VLM_PAGE_EXTRACT_FAILED",
                    message=f"Ошибка VLM на {locator}: {exc}",
                    details={"locator": locator, "page_number": target_page_no},
                )

            processed_pages = idx
            _update_vlm_checkpoint(
                session,
                extract_run,
                items_done=idx,
                items_total=total_targets,
                vlm_rows=len(extracted_rows),
                commit_progress=commit_progress,
            )

            if consecutive_failures >= settings.vlm_max_consecutive_failures:
                record_pipeline_issue(
                    session,
                    job_id=job_id,
                    document_id=document.id,
                    stage_run_id=stage_run_id,
                    scope_type="document",
                    code="VLM_CIRCUIT_BREAKER_OPEN",
                    message=(
                        f"VLM остановлена после {consecutive_failures} последовательных ошибок; "
                        f"обработано {processed_pages} из {total_targets}."
                    ),
                    retryable=True,
                    details={
                        "consecutive_failures": consecutive_failures,
                        "processed_pages": processed_pages,
                        "total_pages": total_targets,
                    },
                )
                break
    finally:
        close_fn = getattr(vlm, "close", None)
        if callable(close_fn):
            close_fn()
    return extracted_rows
