"""Оркестрация извлечения товаров из сканов PDF и изображений через VLM-роутер."""

from __future__ import annotations

from collections.abc import Iterator
import time
from typing import Any
from uuid import UUID

from sqlalchemy.orm import Session

from app.config import Settings
from app.errors import AppError
from app.models import ProcessingJob, ProcessingStageRun, SourceDocument
from app.parsers.fingerprint import content_fingerprint
from app.providers.vlm import OpenRouterVisionProvider, ResilientVisionRouter, iter_pdf_pages_jpeg
from app.services.ai_budget import AIBudgetService
from app.services.cancellation import get_cancellation_registry
from app.services.job_pipeline.stages import record_pipeline_issue
from app.services.job_pipeline.vlm_batch import VlmTarget, effective_batch_limit, execute_vlm_batch
from app.services.job_pipeline.vlm_checkpoint import (
    collect_vlm_targets,
    load_previous_vlm_state,
    load_source_bytes,
    update_vlm_checkpoint,
    vlm_call_cost,
)
from app.services.job_pipeline.vlm_office import non_pdf_vlm_targets

_REAL_OPENROUTER_PROVIDER = OpenRouterVisionProvider


def _check_vlm_controls(settings: Settings, job_id: UUID) -> None:
    """Прерывает VLM по Redis-флагам cancel/stop/pause между батчами."""
    get_cancellation_registry(settings.redis_url).check_control_flags(str(job_id), "vlm_catalog_extract")


def _build_vlm_provider(settings: Settings) -> tuple[Any, bool]:
    """Создаёт VLM-провайдер или роутер; при monkeypatch в тестах сохраняет последовательный режим."""
    gemini_key = settings.gemini_api_key.strip()
    openrouter_key = settings.openrouter_api_key.strip()
    is_monkeypatched = OpenRouterVisionProvider is not _REAL_OPENROUTER_PROVIDER
    if is_monkeypatched and not gemini_key:
        provider = OpenRouterVisionProvider(
            api_key=openrouter_key,
            primary_model=settings.vlm_primary_model,
            url=settings.openrouter_chat_completions_url,
            timeout_seconds=settings.llm_request_timeout_seconds,
        )
        return provider, True

    router = ResilientVisionRouter(
        gemini_api_key=gemini_key,
        gemini_base_url=settings.gemini_base_url,
        openrouter_api_key=openrouter_key,
        openrouter_url=settings.openrouter_chat_completions_url,
        model_priority=settings.vlm_model_priority,
        discover_free=settings.openrouter_discover_free,
        discover_free_limit=settings.openrouter_discover_free_limit,
        auto_free_fallback=settings.openrouter_auto_free_fallback,
        auto_free_attempts=settings.openrouter_auto_free_attempts,
        models_cache_seconds=settings.openrouter_models_cache_seconds,
        models_redis_url=settings.redis_url,
        timeout_seconds=settings.llm_request_timeout_seconds,
        free_timeout_seconds=settings.openrouter_free_timeout_seconds,
        cooldown_seconds=settings.llm_cooldown_seconds,
        timeout_cooldown_seconds=settings.llm_timeout_cooldown_seconds,
        max_concurrency=settings.vlm_concurrency,
        openrouter_provider=(
            OpenRouterVisionProvider(
                api_key=openrouter_key,
                primary_model=settings.vlm_primary_model,
                url=settings.openrouter_chat_completions_url,
                timeout_seconds=settings.llm_request_timeout_seconds,
            )
            if is_monkeypatched and openrouter_key
            else None
        ),
    )
    return router, is_monkeypatched


def _build_pdf_target_iterator(
    session: Session,
    *,
    job_id: UUID,
    document_id: UUID,
    stage_run_id: UUID,
    pdf_bytes: bytes,
    pending_pages: list[tuple[int, str]],
) -> Iterator[VlmTarget]:
    """Потоковый итератор JPEG-страниц PDF с перехватом ошибок рендеринга."""
    locator_by_page = dict(pending_pages)
    try:
        for page_no, img_bytes in iter_pdf_pages_jpeg(
            pdf_bytes,
            page_numbers=[page_no for page_no, _ in pending_pages],
        ):
            if img_bytes:
                yield page_no, img_bytes, "image/jpeg", locator_by_page.get(page_no, f"page={page_no}")
    except Exception as exc:  # noqa: BLE001
        record_pipeline_issue(
            session,
            job_id=job_id,
            document_id=document_id,
            stage_run_id=stage_run_id,
            scope_type="document",
            code="VLM_PDF_RENDER_FAILED",
            message=f"Не удалось отрендерить страницы PDF для VLM: {exc}",
        )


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
    """Извлекает товары через VLM-роутер (Gemini + OpenRouter) с потоковым рендерингом и resume."""
    stage_run_id = extract_run.id
    job = session.get(ProcessingJob, job_id)
    if job is not None and (job.settings_snapshot or {}).get("vlm_disabled"):
        return []
    if not settings.gemini_api_key.strip() and not settings.openrouter_api_key.strip():
        return []

    text_threshold = getattr(settings, "ocr_native_char_threshold", 200)
    pdf_pages, image_blocks = collect_vlm_targets(blocks, text_threshold=text_threshold)
    if not pdf_pages and not image_blocks:
        return []

    raw_bytes = load_source_bytes(
        session,
        settings,
        job_id=job_id,
        document=document,
        stage_run_id=stage_run_id,
        content=content,
    )
    if raw_bytes is None:
        return []

    completed_pages, prev_rows = load_previous_vlm_state(
        session,
        job_id=job_id,
        document_id=document.id,
        current_stage_run_id=stage_run_id,
    )
    extracted_rows: list[dict[str, Any]] = list(prev_rows)
    prev_rows_count = len(prev_rows)

    if pdf_pages:
        total_targets = len(pdf_pages)
        pending_pages = [(page_no, locator) for page_no, locator in pdf_pages if page_no not in completed_pages]
        if not pending_pages:
            update_vlm_checkpoint(
                session,
                extract_run,
                items_done=total_targets,
                items_total=total_targets,
                vlm_rows=len(extracted_rows),
                completed_pages=completed_pages,
                extracted_rows=extracted_rows,
                vlm_incomplete=False,
                prev_rows_count=prev_rows_count,
                commit_progress=commit_progress,
            )
            return extracted_rows
        target_iter = _build_pdf_target_iterator(
            session,
            job_id=job_id,
            document_id=document.id,
            stage_run_id=stage_run_id,
            pdf_bytes=raw_bytes,
            pending_pages=pending_pages,
        )
    else:
        targets = non_pdf_vlm_targets(
            content=raw_bytes,
            mime_type=document.detected_mime_type or document.declared_mime_type or "",
            blocks=blocks,
            image_blocks=image_blocks,
            filename=document.original_filename,
            text_threshold=text_threshold,
        )
        total_targets = len(targets)
        if total_targets == 0:
            return extracted_rows
        target_iter = iter(targets)

    vlm, sequential_only = _build_vlm_provider(settings)
    if int(session.info.get("file_round") or 1) > 1:
        # После сбоя снижаем параллелизм и повторяем только страницы без результата.
        sequential_only = True
    budget = AIBudgetService(session)
    call_cost = vlm_call_cost(settings.vlm_primary_model)
    processed_count = len(completed_pages) if pdf_pages else 0

    if total_targets > 0:
        update_vlm_checkpoint(
            session,
            extract_run,
            items_done=processed_count,
            items_total=total_targets,
            vlm_rows=len(extracted_rows),
            completed_pages=completed_pages if pdf_pages else None,
            extracted_rows=extracted_rows if prev_rows_count else None,
            vlm_incomplete=False,
            prev_rows_count=prev_rows_count,
            commit_progress=commit_progress,
        )

    # Контроль cancel до старта таймера: Redis/сокеты тоже читают time.monotonic.
    _check_vlm_controls(settings, job_id)
    started_at = time.monotonic()
    consecutive_failures = 0
    vlm_incomplete = False
    collected_regions: dict[str, list[dict[str, Any]]] = {}

    try:
        while True:
            batch_limit = effective_batch_limit(vlm, settings, sequential_only=sequential_only)
            batch: list[VlmTarget] = []
            for item in target_iter:
                batch.append(item)
                if len(batch) >= batch_limit:
                    break
            if not batch:
                break

            elapsed = time.monotonic() - started_at
            if elapsed >= settings.vlm_stage_max_seconds:
                vlm_incomplete = True
                record_pipeline_issue(
                    session,
                    job_id=job_id,
                    document_id=document.id,
                    stage_run_id=stage_run_id,
                    scope_type="document",
                    code="VLM_TIME_BUDGET_EXCEEDED",
                    message=(
                        f"Превышен лимит времени VLM ({settings.vlm_stage_max_seconds} с); "
                        f"обработано {processed_count} из {total_targets}."
                    ),
                    retryable=True,
                    details={
                        "processed_pages": processed_count,
                        "total_pages": total_targets,
                        "elapsed_seconds": round(elapsed, 2),
                    },
                )
                update_vlm_checkpoint(
                    session,
                    extract_run,
                    items_done=processed_count,
                    items_total=total_targets,
                    vlm_rows=len(extracted_rows),
                    completed_pages=completed_pages if pdf_pages else None,
                    extracted_rows=extracted_rows,
                    vlm_incomplete=True,
                    prev_rows_count=prev_rows_count,
                    commit_progress=commit_progress,
                )
                break

            reserved_batch: list[VlmTarget] = []
            reservations: dict[str, Any] = {}
            budget_exhausted = False
            for target_page_no, img_bytes, mime, locator in batch:
                try:
                    reservations[locator] = budget.reserve(
                        processing_job_id=job_id,
                        provider=vlm.provider_name,
                        model_id=settings.vlm_primary_model,
                        operation="vlm_catalog_extract",
                        amount=call_cost,
                        currency_code=settings.ai_budget_currency,
                        request_fingerprint=content_fingerprint("vlm", str(document.id), locator),
                    )
                    reserved_batch.append((target_page_no, img_bytes, mime, locator))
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
                    budget_exhausted = True
                    break

            if not reserved_batch:
                update_vlm_checkpoint(
                    session,
                    extract_run,
                    items_done=processed_count + (1 if budget_exhausted else 0),
                    items_total=total_targets,
                    vlm_rows=len(extracted_rows),
                    completed_pages=completed_pages if pdf_pages else None,
                    extracted_rows=extracted_rows,
                    vlm_incomplete=True,
                    prev_rows_count=prev_rows_count,
                    commit_progress=commit_progress,
                )
                break

            # Не держим открытую транзакцию на время HTTP к VLM — иначе /cancel ждёт lock.
            if commit_progress:
                session.commit()
            _check_vlm_controls(settings, job_id)

            batch_regions: dict[str, list[dict[str, Any]]] = {}
            batch_outcomes = execute_vlm_batch(
                vlm,
                reserved_batch,
                filename=document.original_filename,
                tier="heavy" if completed_pages else "standard",
                regions_out=batch_regions,
            )
            collected_regions.update(batch_regions)
            circuit_tripped = False
            for target_page_no, locator, products, page_error in batch_outcomes:
                processed_count += 1
                if page_error is None and products is not None:
                    reservation = reservations.get(locator)
                    if reservation is not None:
                        budget.record_usage(reservation, getattr(vlm, "last_usage", None))
                    extracted_rows.extend(products)
                    consecutive_failures = 0
                    if target_page_no is not None:
                        completed_pages.add(target_page_no)
                else:
                    consecutive_failures += 1
                    record_pipeline_issue(
                        session,
                        job_id=job_id,
                        document_id=document.id,
                        stage_run_id=stage_run_id,
                        scope_type="page",
                        code="VLM_PAGE_EXTRACT_FAILED",
                        message=f"Ошибка VLM на {locator}: {page_error}",
                        details={"locator": locator, "page_number": target_page_no},
                    )
                    if consecutive_failures >= settings.vlm_max_consecutive_failures:
                        circuit_tripped = True
                        vlm_incomplete = True
                        record_pipeline_issue(
                            session,
                            job_id=job_id,
                            document_id=document.id,
                            stage_run_id=stage_run_id,
                            scope_type="document",
                            code="VLM_CIRCUIT_BREAKER_OPEN",
                            message=(
                                f"VLM остановлена после {consecutive_failures} последовательных ошибок; "
                                f"обработано {processed_count} из {total_targets}."
                            ),
                            retryable=True,
                            details={
                                "consecutive_failures": consecutive_failures,
                                "processed_pages": processed_count,
                                "total_pages": total_targets,
                            },
                        )
                        break

            update_vlm_checkpoint(
                session,
                extract_run,
                items_done=processed_count,
                items_total=total_targets,
                vlm_rows=len(extracted_rows),
                completed_pages=completed_pages if pdf_pages else None,
                extracted_rows=extracted_rows if (vlm_incomplete or prev_rows_count or pdf_pages) else None,
                vlm_incomplete=vlm_incomplete,
                prev_rows_count=prev_rows_count,
                commit_progress=commit_progress,
            )

            if circuit_tripped or budget_exhausted:
                break
        if pdf_pages and len(completed_pages) < total_targets:
            vlm_incomplete = True
            update_vlm_checkpoint(
                session,
                extract_run,
                items_done=len(completed_pages),
                items_total=total_targets,
                vlm_rows=len(extracted_rows),
                completed_pages=completed_pages,
                extracted_rows=extracted_rows,
                vlm_incomplete=True,
                prev_rows_count=prev_rows_count,
                commit_progress=commit_progress,
            )
    finally:
        if collected_regions:
            checkpoint = dict(extract_run.checkpoint or {})
            existing_regions = dict(checkpoint.get("vlm_image_regions") or {})
            existing_regions.update(collected_regions)
            checkpoint["vlm_image_regions"] = existing_regions
            extract_run.checkpoint = checkpoint
            session.flush()
        close_fn = getattr(vlm, "close", None)
        if callable(close_fn):
            close_fn()
    return extracted_rows
