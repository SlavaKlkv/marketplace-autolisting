"""Поиск и загрузка marketplace mapping по коду для API экспорта."""

from __future__ import annotations

from pathlib import Path

from app.config import Settings
from app.errors import AppError, ErrorCategory
from app.export.mapping import ListingMapping, MappingValidationError, find_mapping_file, load_mapping


def mapping_dirs(settings: Settings) -> list[Path]:
    """Каталоги поиска mapping: настройка, смонтированный /app/configs, каталог репозитория."""
    dirs: list[Path] = []
    if settings.export_mappings_dir:
        dirs.append(Path(settings.export_mappings_dir))
    dirs.append(Path("/app/configs/marketplace_mappings"))
    # app/export/mapping_resolver.py → parents[3] = корень репозитория
    dirs.append(Path(__file__).resolve().parents[3] / "configs" / "marketplace_mappings")
    return dirs


def load_mapping_or_error(settings: Settings, code: str) -> ListingMapping:
    """Находит и валидирует mapping; ошибки → AppError."""
    path = find_mapping_file(code, mapping_dirs(settings))
    if path is None:
        raise AppError(
            code="MAPPING_NOT_FOUND",
            message="Шаблон marketplace mapping не найден.",
            category=ErrorCategory.BUSINESS_VALIDATION,
            http_status=404,
        )
    try:
        return load_mapping(path)
    except MappingValidationError as exc:
        raise AppError(
            code="MAPPING_INVALID",
            message=str(exc),
            category=ErrorCategory.SCHEMA_VALIDATION,
            http_status=422,
        ) from exc
