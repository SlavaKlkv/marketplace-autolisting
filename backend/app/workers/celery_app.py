"""Конфигурация Celery с разделением очередей `catalog_processing` и `model_io` (раздел 8.2 ТЗ)."""

from typing import Any

from celery import Celery
from celery.signals import setup_logging, worker_process_shutdown

from app.config import get_settings
from app.logging_config import configure_logging

QUEUE_CATALOG_PROCESSING = "catalog_processing"
QUEUE_MODEL_IO = "model_io"


@worker_process_shutdown.connect
def _dispose_worker_resources(**_kwargs: Any) -> None:
    """Освобождает пулы БД и Redis при завершении дочернего процесса воркера."""
    from app.services.redis_client import close_redis_clients
    from app.workers.worker_db import dispose_worker_sync_engine

    dispose_worker_sync_engine()
    close_redis_clients()


@setup_logging.connect
def _configure_celery_logging(**_kwargs: Any) -> None:
    """Подключает глобальный `structlog` вместо стандартного форматтера Celery."""
    settings = get_settings()
    configure_logging(
        level=settings.log_level,
        log_format=settings.log_format,
        environment=settings.environment,
    )


def create_celery_app() -> Celery:
    """Создаёт и настраивает приложение Celery с RabbitMQ в роли брокера."""
    settings = get_settings()
    app = Celery(
        "marketplace_autolisting",
        broker=settings.rabbitmq_url,
        include=["app.workers.tasks"],
    )
    app.conf.update(
        task_serializer="json",
        accept_content=["json"],
        result_serializer="json",
        timezone="UTC",
        enable_utc=True,
        task_default_queue=QUEUE_CATALOG_PROCESSING,
        # Разделение CPU-bound обработки каталогов и сетевых вызовов LLM/поиска
        task_routes={
            "app.workers.tasks.process_document_stage": {"queue": QUEUE_CATALOG_PROCESSING},
            "app.workers.tasks.resume_card_generation_stage": {"queue": QUEUE_CATALOG_PROCESSING},
            "app.workers.tasks.finalize_job_products": {"queue": QUEUE_CATALOG_PROCESSING},
            "app.workers.tasks.reconcile_stale_stage_runs": {"queue": QUEUE_CATALOG_PROCESSING},
            "app.workers.tasks.apply_job_retention": {"queue": QUEUE_CATALOG_PROCESSING},
        },
        # Для долгих идемпотентных задач подтверждаем выполнение после завершения
        task_acks_late=True,
        worker_prefetch_multiplier=1,
        task_soft_time_limit=300,
        task_time_limit=360,
        # Единственный активный Beat scheduler запускает ReconciliationJob каждые 5 минут
        beat_schedule={
            "reconcile-stale-stage-runs": {
                "task": "app.workers.tasks.reconcile_stale_stage_runs",
                "schedule": 300.0,
            },
            "apply-job-retention": {
                "task": "app.workers.tasks.apply_job_retention",
                "schedule": 86_400.0,
            },
        },
    )
    return app


celery_app = create_celery_app()
