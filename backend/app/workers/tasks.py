"""Идемпотентные задачи Celery для очередей `catalog_processing` и `model_io`."""

from __future__ import annotations

from app.config import get_settings
from app.services.job_retention import run_job_retention
from app.workers.celery_app import celery_app
from app.workers.stages.document import run_process_document_stage
from app.workers.stages.finalize import run_finalize_job_products
from app.workers.stages.helpers import _finish_document, _pause_for_ai_decision
from app.workers.stages.reconcile import run_reconcile_stale_stage_runs
from app.workers.stages.resume import run_resume_card_generation_stage
from app.workers.worker_db import get_worker_sync_session_factory

__all__ = [
    "_finish_document",
    "_pause_for_ai_decision",
    "get_worker_sync_session_factory",
    "finalize_job_products",
    "process_document_stage",
    "reconcile_stale_stage_runs",
    "resume_card_generation_stage",
    "run_job_retention_task",
]


@celery_app.task(
    name="app.workers.tasks.process_document_stage",
    # Тяжёлый файл: парсинг PDF до 500 стр., VLM (бюджет 20 мин) и структурирование.
    # Держим час с запасом, но без вечного зависания (1 ч + 5 мин на доработку).
    soft_time_limit=3600,
    time_limit=3900,
)
def process_document_stage(
    job_id: str,
    document_id: str,
    object_key: str,
    round_number: int = 1,
    *,
    resume_attempt: int = 0,
) -> dict[str, str]:
    """`source_parse`, затем подготовка карточек до READY_FOR_REVIEW (без publish)."""
    return run_process_document_stage(
        job_id,
        document_id,
        object_key,
        round_number,
        resume_attempt=resume_attempt,
    )


@celery_app.task(
    name="app.workers.tasks.finalize_job_products",
    # Card LLM на десятки SKU: дефолт 300s режет job раньше конца.
    soft_time_limit=7200,
    time_limit=7500,
)
def finalize_job_products(job_id: str) -> dict[str, str]:
    """После всех файлов сопоставляет товары и только затем создаёт карточки."""
    return run_finalize_job_products(job_id)


@celery_app.task(
    name="app.workers.tasks.resume_card_generation_stage",
    soft_time_limit=7200,
    time_limit=7500,
)
def resume_card_generation_stage(
    job_id: str, document_id: str, *, expected_ai_round: int | None = None
) -> dict[str, str]:
    """Продолжает генерацию оставшихся карточек после решения пользователя."""
    return run_resume_card_generation_stage(job_id, document_id, expected_ai_round=expected_ai_round)


@celery_app.task(name="app.workers.tasks.reconcile_stale_stage_runs")
def reconcile_stale_stage_runs() -> dict[str, str | int]:
    """Возобновляет осиротевшие документы после потери worker, сохраняя чекпоинты."""
    return run_reconcile_stale_stage_runs()


@celery_app.task(name="app.workers.tasks.apply_job_retention")
def run_job_retention_task() -> dict[str, int]:
    """Архивирует неактивные загрузки (90 дней) и удаляет старый архив (365 дней)."""
    _, session_factory = get_worker_sync_session_factory()
    with session_factory() as session:
        return run_job_retention(session, get_settings())
