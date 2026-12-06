"""Базовые идемпотентные задачи Celery для очередей `catalog_processing` и `model_io`."""

from app.workers.celery_app import celery_app


@celery_app.task(name="app.workers.tasks.process_document_stage")
def process_document_stage(job_id: str, document_id: str, object_key: str) -> dict[str, str]:
    """Каркасная задача обработки документа; принимает только идентификаторы и ключ S3."""
    return {"status": "accepted", "job_id": job_id, "document_id": document_id, "object_key": object_key}


@celery_app.task(name="app.workers.tasks.run_model_io_stage")
def run_model_io_stage(job_id: str, stage_run_id: str) -> dict[str, str]:
    """Каркасная задача сетевого вызова модели в выделенном пуле `model_io`."""
    return {"status": "accepted", "job_id": job_id, "stage_run_id": stage_run_id}


@celery_app.task(name="app.workers.tasks.reconcile_stale_stage_runs")
def reconcile_stale_stage_runs() -> dict[str, str]:
    """Периодическая сверка зависших запусков этапов (`ReconciliationJob`)."""
    return {"status": "checked"}
