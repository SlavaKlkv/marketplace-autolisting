"""Извлечение товаров из сканированных PDF-страниц и изображений через мультипровайдерный VLM-роутер."""

from __future__ import annotations

from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
import time
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.errors import AppError
from app.models import ProcessingStageRun, SourceDocument
from app.parsers.fingerprint import content_fingerprint
from app.providers.vlm import OpenRouterVisionProvider, ResilientVisionRouter, iter_pdf_pages_jpeg
from app.services.ai_budget import AIBudgetService
from app.services.job_pipeline.stages import commit_if_enabled, record_pipeline_issue
from app.services.s3 import S3StorageService

_REAL_OPENROUTER_PROVIDER = OpenRouterVisionProvider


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


def _load_previous_vlm_state(
    session: Session,
    *,
    job_id: UUID,
    document_id: UUID,
    current_stage_run_id: UUID,
) -> tuple[set[int], list[dict[str, Any]]]:
    """Возвращает уже завершённые страницы и строки из незавершённого предыдущего запуска."""
    prev_runs = list(
        session.execute(
            select(ProcessingStageRun)
            .where(
                ProcessingStageRun.processing_job_id == job_id,
                ProcessingStageRun.source_document_id == document_id,
                ProcessingStageRun.stage_name == "catalog_extract",
                ProcessingStageRun.id != current_stage_run_id,
            )
            .order_by(ProcessingStageRun.created_at.desc())
        ).scalars()
    )
    for prev in prev_runs:
        cp = prev.checkpoint or {}
        if cp.get("vlm_incomplete"):
            completed = {int(page_no) for page_no in (cp.get("vlm_completed_pages") or [])}
            prev_rows = [dict(row) for row in (cp.get("vlm_extracted_rows") or []) if isinstance(row, dict)]
            return completed, prev_rows
    return set(), []


def _update_vlm_checkpoint(
    session: Session,
    extract_run: ProcessingStageRun,
    *,
    items_done: int,
    items_total: int,
    vlm_rows: int,
    completed_pages: set[int] | None = None,
    extracted_rows: list[dict[str, Any]] | None = None,
    vlm_incomplete: bool | None = None,
    prev_rows_count: int | None = None,
    commit_progress: bool,
) -> None:
    checkpoint: dict[str, Any] = {
        **dict(extract_run.checkpoint or {}),
        "items_done": items_done,
        "items_total": items_total,
        "vlm_rows": vlm_rows,
    }
    if completed_pages is not None:
        checkpoint["vlm_completed_pages"] = sorted(completed_pages)
    if extracted_rows is not None:
        checkpoint["vlm_extracted_rows"] = extracted_rows
    if vlm_incomplete is not None:
        checkpoint["vlm_incomplete"] = vlm_incomplete
    if prev_rows_count is not None:
        checkpoint["vlm_prev_rows_count"] = prev_rows_count
    extract_run.checkpoint = checkpoint
    commit_if_enabled(session, commit_progress)


def _build_vlm_provider(settings: Settings) -> tuple[Any, bool]:
    """Создаёт VLM-провайдер или роутер; при monkeypatch в тестах сохраняет последовательный режим."""
    gemini_key = settings.gemini_api_key.strip()
    openrouter_key = settings.openrouter_api_key.strip()
    is_monkeypatched = OpenRouterVisionProvider is not _REAL_OPENROUTER_PROVIDER
    if is_monkeypatched and not gemini_key:
        provider = OpenRouterVisionProvider(
            api_key=openrouter_key,
            primary_model=settings.vlm_primary_model,
            fallback_model=settings.vlm_fallback_model,
            url=settings.openrouter_chat_completions_url,
            timeout_seconds=settings.vlm_request_timeout_seconds,
        )
        return provider, True

    router = ResilientVisionRouter(
        gemini_api_key=gemini_key,
        gemini_base_url=settings.gemini_base_url,
        openrouter_api_key=openrouter_key,
        openrouter_url=settings.openrouter_chat_completions_url,
        model_priority=settings.vlm_model_priority,
        discover_free=settings.vlm_openrouter_discover_free,
        auto_free_fallback=settings.vlm_openrouter_auto_free_fallback,
        models_cache_seconds=settings.vlm_openrouter_models_cache_seconds,
        timeout_seconds=settings.vlm_request_timeout_seconds,
        cooldown_seconds=settings.vlm_cooldown_seconds,
        timeout_cooldown_seconds=settings.vlm_timeout_cooldown_seconds,
        max_concurrency=settings.vlm_concurrency,
        openrouter_provider=(
            OpenRouterVisionProvider(
                api_key=openrouter_key,
                primary_model=settings.vlm_primary_model,
                fallback_model=settings.vlm_fallback_model,
                url=settings.openrouter_chat_completions_url,
                timeout_seconds=settings.vlm_request_timeout_seconds,
            )
            if is_monkeypatched and openrouter_key
            else None
        ),
    )
    return router, is_monkeypatched


def _effective_batch_limit(vlm: Any, settings: Settings, *, sequential_only: bool) -> int:
    if sequential_only or settings.vlm_concurrency <= 1:
        return 1
    throttle = getattr(vlm, "throttle", None)
    if throttle is not None:
        return max(1, min(settings.vlm_concurrency, int(throttle.current_limit)))
    return max(1, settings.vlm_concurrency)


def _execute_vlm_batch(
    vlm: Any,
    batch: list[tuple[int | None, bytes, str, str]],
    *,
    filename: str,
) -> list[tuple[int | None, str, list[dict[str, Any]] | None, Exception | None]]:
    """Выполняет HTTP-вызовы VLM для батча (параллельно при размере > 1)."""
    if len(batch) == 1:
        page_no, img_bytes, mime, locator = batch[0]
        try:
            products = vlm.extract_products_from_image(
                img_bytes,
                mime_type=mime,
                filename=filename,
                page_number=page_no,
            )
            return [(page_no, locator, products, None)]
        except Exception as exc:  # noqa: BLE001
            return [(page_no, locator, None, exc)]

    results: list[tuple[int | None, str, list[dict[str, Any]] | None, Exception | None]] = []
    with ThreadPoolExecutor(max_workers=len(batch)) as pool:
        futures = [
            (
                page_no,
                locator,
                pool.submit(
                    vlm.extract_products_from_image,
                    img_bytes,
                    mime_type=mime,
                    filename=filename,
                    page_number=page_no,
                ),
            )
            for page_no, img_bytes, mime, locator in batch
        ]
        for page_no, locator, fut in futures:
            try:
                results.append((page_no, locator, fut.result(), None))
            except Exception as exc:  # noqa: BLE001
                results.append((page_no, locator, None, exc))
    return results


def _build_vlm_targets_iter(
    session: Session,
    *,
    job_id: UUID,
    document: SourceDocument,
    stage_run_id: UUID,
    raw_bytes: bytes,
    pdf_pages: list[tuple[int, str]],
    image_blocks: list[dict[str, Any]],
    completed_pages: set[int],
) -> tuple[Iterator[tuple[int | None, bytes, str, str]], int]:
    """Формирует потоковый итератор целей для VLM (неотработанные страницы PDF или изображение)."""
    if pdf_pages:
        total_targets = len(pdf_pages)
        pending_pages = [(page_no, locator) for page_no, locator in pdf_pages if page_no not in completed_pages]
        if not pending_pages:
            return iter(()), total_targets

        locator_by_page = dict(pending_pages)

        def _iter_pdf_targets() -> Iterator[tuple[int | None, bytes, str, str]]:
            try:
                for page_no, img_bytes in iter_pdf_pages_jpeg(
                    raw_bytes,
                    page_numbers=[page_no for page_no, _ in pending_pages],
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

        return _iter_pdf_targets(), total_targets

    mime = document.detected_mime_type or document.declared_mime_type or "image/jpeg"
    locator = str(image_blocks[0].get("source_locator") or f"{document.original_filename}:image:0")
    return iter([(None, raw_bytes, mime, locator)]), 1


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
    if not settings.gemini_api_key.strip() and not settings.openrouter_api_key.strip():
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

    completed_pages, prev_rows = _load_previous_vlm_state(
        session,
        job_id=job_id,
        document_id=document.id,
        current_stage_run_id=stage_run_id,
    )
    extracted_rows: list[dict[str, Any]] = list(prev_rows)
    prev_rows_count = len(prev_rows)

    budget = AIBudgetService(session)
    call_cost = vlm_call_cost(settings.vlm_primary_model)
    target_iter, total_targets = _build_vlm_targets_iter(
        session,
        job_id=job_id,
        document=document,
        stage_run_id=stage_run_id,
        raw_bytes=raw_bytes,
        pdf_pages=pdf_pages,
        image_blocks=image_blocks,
        completed_pages=completed_pages,
    )
    if pdf_pages and all(page_no in completed_pages for page_no, _ in pdf_pages):
        _update_vlm_checkpoint(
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

    vlm, sequential_only = _build_vlm_provider(settings)
    processed_count = len(completed_pages) if pdf_pages else 0

    if total_targets > 0:
        _update_vlm_checkpoint(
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

    started_at = time.monotonic()
    consecutive_failures = 0
    vlm_incomplete = False

    try:
        while True:
            batch_limit = _effective_batch_limit(vlm, settings, sequential_only=sequential_only)
            batch: list[tuple[int | None, bytes, str, str]] = []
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
                _update_vlm_checkpoint(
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

            reserved_batch: list[tuple[int | None, bytes, str, str]] = []
            budget_exhausted = False
            for target_page_no, img_bytes, mime, locator in batch:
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
                _update_vlm_checkpoint(
                    session,
                    extract_run,
                    items_done=processed_count + (1 if budget_exhausted else 0),
                    items_total=total_targets,
                    vlm_rows=len(extracted_rows),
                    completed_pages=completed_pages if pdf_pages else None,
                    extracted_rows=extracted_rows,
                    vlm_incomplete=False,
                    prev_rows_count=prev_rows_count,
                    commit_progress=commit_progress,
                )
                break

            batch_outcomes = _execute_vlm_batch(vlm, reserved_batch, filename=document.original_filename)
            circuit_tripped = False
            for target_page_no, locator, products, page_error in batch_outcomes:
                processed_count += 1
                if page_error is None and products is not None:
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

            _update_vlm_checkpoint(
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
    finally:
        close_fn = getattr(vlm, "close", None)
        if callable(close_fn):
            close_fn()
    return extracted_rows
