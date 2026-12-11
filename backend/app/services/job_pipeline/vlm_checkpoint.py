"""Сбор VLM-целей, загрузка исходников и работа с чекпоинтами resume."""

from __future__ import annotations

from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.models import ProcessingStageRun, SourceDocument
from app.services.job_pipeline.stages import commit_if_enabled, record_pipeline_issue
from app.services.s3 import S3StorageService


def vlm_call_cost(model: str) -> Decimal:
    """Оценка стоимости одного VLM-вызова для резервирования бюджета."""
    return Decimal("0") if ":free" in model else Decimal("0.01")


def collect_vlm_targets(
    blocks: list[dict[str, Any]],
    *,
    text_threshold: int,
) -> tuple[list[tuple[int, str]], list[dict[str, Any]]]:
    """Разделяет блоки документа на страницы PDF без текста и отдельные изображения."""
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


def load_source_bytes(
    session: Session,
    settings: Settings,
    *,
    job_id: UUID,
    document: SourceDocument,
    stage_run_id: UUID,
    content: bytes | None,
) -> bytes | None:
    """Возвращает байты исходного документа из аргумента или S3-карантина."""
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


def load_previous_vlm_state(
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


def update_vlm_checkpoint(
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
    """Обновляет чекпоинт этапа VLM для прогресса UI и последующего resume."""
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
