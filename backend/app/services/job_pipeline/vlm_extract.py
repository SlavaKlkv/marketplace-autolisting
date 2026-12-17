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


def _reserve_batch_budget(
    session: Session,
    *,
    budget: AIBudgetService,
    settings: Settings,
    vlm: Any,
    job_id: UUID,
    document_id: UUID,
    stage_run_id: UUID,
    batch: list[VlmTarget],
    call_cost: Any,
) -> tuple[list[VlmTarget], dict[str, Any], bool]:
    """Резервирует AI-бюджет под батч; при нехватке фиксирует issue."""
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
                request_fingerprint=content_fingerprint("vlm", str(document_id), locator),
            )
            reserved_batch.append((target_page_no, img_bytes, mime, locator))
        except AppError as exc:
            record_pipeline_issue(
                session,
                job_id=job_id,
                document_id=document_id,
                stage_run_id=stage_run_id,
                scope_type="document",
                code=exc.code,
                message=exc.message,
                retryable=exc.retryable,
            )
            budget_exhausted = True
            break
    return reserved_batch, reservations, budget_exhausted


def _apply_batch_outcomes(
    session: Session,
    *,
    settings: Settings,
    job_id: UUID,
    document_id: UUID,
    stage_run_id: UUID,
    budget: AIBudgetService,
    vlm: Any,
    reservations: dict[str, Any],
    batch_outcomes: list[Any],
    extracted_rows: list[dict[str, Any]],
    completed_pages: set[int],
    total_targets: int,
    state: dict[str, Any],
) -> bool:
    """Применяет результаты батча VLM (удачи, ошибки страниц, circuit breaker).

    Обновляет `state` (`processed_count`, `consecutive_failures`, `vlm_incomplete`).
    Возвращает `circuit_tripped`.
    """
    circuit_tripped = False
    for target_page_no, locator, products, page_error in batch_outcomes:
        state["processed_count"] += 1
        if page_error is None and products is not None:
            reservation = reservations.get(locator)
            if reservation is not None:
                budget.record_usage(reservation, getattr(vlm, "last_usage", None))
            for row in products:
                if isinstance(row, dict) and target_page_no is not None:
                    # Страница PDF нужна дальше для привязки фото-регионов к товарам своей страницы.
                    row["_source_page_number"] = target_page_no
            extracted_rows.extend(products)
            state["consecutive_failures"] = 0
            if target_page_no is not None:
                completed_pages.add(target_page_no)
            continue
        state["consecutive_failures"] += 1
        record_pipeline_issue(
            session,
            job_id=job_id,
            document_id=document_id,
            stage_run_id=stage_run_id,
            scope_type="page",
            code="VLM_PAGE_EXTRACT_FAILED",
            message=f"Ошибка VLM на {locator}: {page_error}",
            details={"locator": locator, "page_number": target_page_no},
        )
        if state["consecutive_failures"] >= settings.vlm_max_consecutive_failures:
            circuit_tripped = True
            state["vlm_incomplete"] = True
            record_pipeline_issue(
                session,
                job_id=job_id,
                document_id=document_id,
                stage_run_id=stage_run_id,
                scope_type="document",
                code="VLM_CIRCUIT_BREAKER_OPEN",
                message=(
                    f"VLM остановлена после {state['consecutive_failures']} последовательных ошибок; "
                    f"обработано {state['processed_count']} из {total_targets}."
                ),
                retryable=True,
                details={
                    "consecutive_failures": state["consecutive_failures"],
                    "processed_pages": state["processed_count"],
                    "total_pages": total_targets,
                },
            )
            break
    return circuit_tripped


def _record_time_budget_exceeded(
    session: Session,
    *,
    settings: Settings,
    job_id: UUID,
    document_id: UUID,
    stage_run_id: UUID,
    processed_count: int,
    total_targets: int,
    elapsed: float,
) -> None:
    """Фиксирует превышение лимита времени стадии VLM."""
    record_pipeline_issue(
        session,
        job_id=job_id,
        document_id=document_id,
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


class _VlmLoopState:
    """Мутабельное состояние батч-цикла VLM (счётчики обработанных/отказных страниц)."""

    __slots__ = ("processed_count", "consecutive_failures", "vlm_incomplete")

    def __init__(self, *, processed_count: int, consecutive_failures: int, vlm_incomplete: bool) -> None:
        self.processed_count = processed_count
        self.consecutive_failures = consecutive_failures
        self.vlm_incomplete = vlm_incomplete


def _run_vlm_batches(
    *,
    session: Session,
    settings: Settings,
    job_id: UUID,
    document: Any,
    stage_run_id: UUID,
    vlm: Any,
    target_iter: Iterator[VlmTarget],
    sequential_only: bool,
    budget: AIBudgetService,
    call_cost: Any,
    started_at: float,
    total_targets: int,
    extracted_rows: list[dict[str, Any]],
    completed_pages: set[int],
    prev_rows_count: int,
    pdf_pages: list[Any],
    collected_regions: dict[str, list[dict[str, Any]]],
    state: _VlmLoopState,
    checkpoint: Any,
    commit_progress: bool,
) -> None:
    """Основной цикл обработки батчей VLM с контролем времени, бюджета и circuit breaker."""
    while True:
        batch_limit = effective_batch_limit(vlm, settings, sequential_only=sequential_only)
        batch: list[VlmTarget] = []
        for item in target_iter:
            batch.append(item)
            if len(batch) >= batch_limit:
                break
        if not batch:
            return

        elapsed = time.monotonic() - started_at
        if elapsed >= settings.vlm_stage_max_seconds:
            state.vlm_incomplete = True
            _record_time_budget_exceeded(
                session,
                settings=settings,
                job_id=job_id,
                document_id=document.id,
                stage_run_id=stage_run_id,
                processed_count=state.processed_count,
                total_targets=total_targets,
                elapsed=elapsed,
            )
            checkpoint(items_done=state.processed_count, vlm_incomplete_flag=True, rows=extracted_rows)
            return

        reserved_batch, reservations, budget_exhausted = _reserve_batch_budget(
            session,
            budget=budget,
            settings=settings,
            vlm=vlm,
            job_id=job_id,
            document_id=document.id,
            stage_run_id=stage_run_id,
            batch=batch,
            call_cost=call_cost,
        )
        if not reserved_batch:
            checkpoint(
                items_done=state.processed_count + (1 if budget_exhausted else 0),
                vlm_incomplete_flag=True,
                rows=extracted_rows,
            )
            return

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
        outcome_state: dict[str, Any] = {
            "processed_count": state.processed_count,
            "consecutive_failures": state.consecutive_failures,
            "vlm_incomplete": state.vlm_incomplete,
        }
        circuit_tripped = _apply_batch_outcomes(
            session,
            settings=settings,
            job_id=job_id,
            document_id=document.id,
            stage_run_id=stage_run_id,
            budget=budget,
            vlm=vlm,
            reservations=reservations,
            batch_outcomes=batch_outcomes,
            extracted_rows=extracted_rows,
            completed_pages=completed_pages,
            total_targets=total_targets,
            state=outcome_state,
        )
        state.processed_count = outcome_state["processed_count"]
        state.consecutive_failures = outcome_state["consecutive_failures"]
        state.vlm_incomplete = outcome_state["vlm_incomplete"]

        checkpoint(
            items_done=state.processed_count,
            vlm_incomplete_flag=state.vlm_incomplete,
            rows=extracted_rows if (state.vlm_incomplete or prev_rows_count or pdf_pages) else None,
        )
        if circuit_tripped or budget_exhausted:
            return


def _prepare_vlm_targets(
    session: Session,
    *,
    extract_run: ProcessingStageRun,
    document: SourceDocument,
    pdf_pages: list[Any],
    image_blocks: list[Any],
    blocks: list[dict[str, Any]],
    raw_bytes: bytes,
    completed_pages: set[int],
    extracted_rows: list[dict[str, Any]],
    prev_rows_count: int,
    stage_run_id: UUID,
    job_id: UUID,
    text_threshold: int,
    commit_progress: bool,
) -> tuple[Iterator[VlmTarget] | None, int]:
    """Готовит итератор целевых страниц/изображений и их общее число.

    Возвращает `(None, total_targets)`, если обрабатывать нечего.
    """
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
            return None, total_targets
        return (
            _build_pdf_target_iterator(
                session,
                job_id=job_id,
                document_id=document.id,
                stage_run_id=stage_run_id,
                pdf_bytes=raw_bytes,
                pending_pages=pending_pages,
            ),
            total_targets,
        )
    targets = non_pdf_vlm_targets(
        content=raw_bytes,
        mime_type=document.detected_mime_type or document.declared_mime_type or "",
        blocks=blocks,
        image_blocks=image_blocks,
        filename=document.original_filename,
        text_threshold=text_threshold,
    )
    total_targets = len(targets)
    return (iter(targets) if total_targets else None), total_targets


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

    target_iter, total_targets = _prepare_vlm_targets(
        session,
        extract_run=extract_run,
        document=document,
        pdf_pages=pdf_pages,
        image_blocks=image_blocks,
        blocks=blocks,
        raw_bytes=raw_bytes,
        completed_pages=completed_pages,
        extracted_rows=extracted_rows,
        prev_rows_count=prev_rows_count,
        stage_run_id=stage_run_id,
        job_id=job_id,
        text_threshold=text_threshold,
        commit_progress=commit_progress,
    )
    if target_iter is None:
        return extracted_rows

    vlm, sequential_only = _build_vlm_provider(settings)
    if int(session.info.get("file_round") or 1) > 1:
        # После сбоя снижаем параллелизм и повторяем только страницы без результата.
        sequential_only = True
    budget = AIBudgetService(session)
    call_cost = vlm_call_cost(settings.vlm_primary_model)
    processed_count = len(completed_pages) if pdf_pages else 0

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

    def _checkpoint(
        *,
        items_done: int,
        vlm_incomplete_flag: bool,
        rows: list[dict[str, Any]] | None,
    ) -> None:
        update_vlm_checkpoint(
            session,
            extract_run,
            items_done=items_done,
            items_total=total_targets,
            vlm_rows=len(extracted_rows),
            completed_pages=completed_pages if pdf_pages else None,
            extracted_rows=rows,
            vlm_incomplete=vlm_incomplete_flag,
            prev_rows_count=prev_rows_count,
            commit_progress=commit_progress,
        )

    try:
        loop_state = _VlmLoopState(
            processed_count=processed_count,
            consecutive_failures=consecutive_failures,
            vlm_incomplete=vlm_incomplete,
        )
        _run_vlm_batches(
            session=session,
            settings=settings,
            job_id=job_id,
            document=document,
            stage_run_id=stage_run_id,
            vlm=vlm,
            target_iter=target_iter,
            sequential_only=sequential_only,
            budget=budget,
            call_cost=call_cost,
            started_at=started_at,
            total_targets=total_targets,
            extracted_rows=extracted_rows,
            completed_pages=completed_pages,
            prev_rows_count=prev_rows_count,
            pdf_pages=pdf_pages,
            collected_regions=collected_regions,
            state=loop_state,
            checkpoint=_checkpoint,
            commit_progress=commit_progress,
        )
        processed_count = loop_state.processed_count
        vlm_incomplete = loop_state.vlm_incomplete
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
        _finalize_vlm_run(session, extract_run, vlm, collected_regions)
    return extracted_rows


def _finalize_vlm_run(
    session: Session,
    extract_run: ProcessingStageRun,
    vlm: Any,
    collected_regions: dict[str, list[dict[str, Any]]],
) -> None:
    """Сохраняет собранные image-регионы в checkpoint и закрывает VLM-провайдер."""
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
