"""Единая конфигурация структурного логирования на базе structlog поверх stdlib logging."""

from __future__ import annotations

import logging
import sys
from typing import Any, Literal, cast

import structlog

LogFormat = Literal["console", "json"]

_NOISY_THIRD_PARTY_LOGGERS = (
    "httpx",
    "httpcore",
    "botocore",
    "boto3",
    "urllib3",
    "pika",
)


def resolve_log_format(log_format: str, environment: str) -> LogFormat:
    """Определяет итоговый формат вывода логов (`console` или `json`)."""
    normalized = log_format.strip().lower()
    if normalized == "json":
        return "json"
    if normalized == "console":
        return "console"
    return "json" if environment.strip().lower() == "prod" else "console"


def _resolve_log_level(level: str) -> int:
    """Преобразует строковый уровень логирования в числовую константу `logging`."""
    candidate = logging.getLevelName(level.strip().upper())
    return candidate if isinstance(candidate, int) else logging.INFO


def configure_logging(
    level: str = "INFO",
    log_format: str = "auto",
    environment: str = "dev",
) -> None:
    """Идемпотентно настраивает `structlog` и стандартный `logging` для API и воркеров."""
    resolved_level = _resolve_log_level(level)
    resolved_format = resolve_log_format(log_format, environment)

    shared_processors: list[structlog.types.Processor] = [
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.add_logger_name,
        structlog.stdlib.add_log_level,
        structlog.stdlib.PositionalArgumentsFormatter(),
        structlog.processors.TimeStamper(fmt="iso", utc=True),
        structlog.processors.StackInfoRenderer(),
    ]

    foreign_processors: list[structlog.types.Processor]
    if resolved_format == "json":
        renderer: structlog.types.Processor = structlog.processors.JSONRenderer(ensure_ascii=False)
        foreign_processors = [*shared_processors, structlog.processors.format_exc_info]
    else:
        renderer = structlog.dev.ConsoleRenderer()
        foreign_processors = list(shared_processors)

    structlog.configure(
        processors=[
            *shared_processors,
            structlog.stdlib.ProcessorFormatter.wrap_for_formatter,
        ],
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
        cache_logger_on_first_use=False,
    )

    formatter = structlog.stdlib.ProcessorFormatter(
        foreign_pre_chain=foreign_processors,
        processors=[
            structlog.stdlib.ProcessorFormatter.remove_processors_meta,
            renderer,
        ],
    )

    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(formatter)

    root_logger = logging.getLogger()
    root_logger.handlers.clear()
    root_logger.addHandler(handler)
    root_logger.setLevel(resolved_level)

    # Перенаправляем логгеры uvicorn в root, чтобы не было дублирования и разнобоя формата
    for uvicorn_logger_name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        uvicorn_logger = logging.getLogger(uvicorn_logger_name)
        uvicorn_logger.handlers.clear()
        uvicorn_logger.propagate = True

    third_party_level = logging.WARNING if resolved_level > logging.DEBUG else resolved_level
    for noisy_name in _NOISY_THIRD_PARTY_LOGGERS:
        logging.getLogger(noisy_name).setLevel(third_party_level)


def get_logger(name: str | None = None) -> structlog.stdlib.BoundLogger:
    """Возвращает типизированный `BoundLogger` для модуля."""
    return cast(structlog.stdlib.BoundLogger, structlog.get_logger(name))


def bind_log_context(**kwargs: Any) -> None:
    """Привязывает поля к текущему контексту выполнения (`request_id`, `job_id` и т. п.)."""
    structlog.contextvars.bind_contextvars(**kwargs)


def clear_log_context() -> None:
    """Очищает привязанный контекст логирования в конце запроса или задачи."""
    structlog.contextvars.clear_contextvars()
