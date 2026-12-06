"""Конфигурируемые лимиты ресурсов парсеров."""

from dataclasses import dataclass

from app.config import Settings


@dataclass(frozen=True, slots=True)
class ParserResourceLimits:
    """Ограничения размера и числа страниц/ячеек для SourceParser."""

    max_file_size_bytes: int
    max_pdf_pages: int
    max_csv_rows: int = 200_000
    max_xlsx_rows_per_sheet: int = 200_000
    max_zip_members: int = 2_000
    max_uncompressed_bytes: int = 512 * 1024 * 1024


def limits_from_settings(settings: Settings) -> ParserResourceLimits:
    """Строит лимиты парсеров из конфигурации приложения."""
    return ParserResourceLimits(
        max_file_size_bytes=settings.max_file_size_mib * 1024 * 1024,
        max_pdf_pages=settings.max_pdf_pages,
    )


def ensure_size_within_limit(content: bytes, limits: ParserResourceLimits) -> None:
    """Отклоняет слишком большой входной буфер."""
    from app.errors import AppError, ErrorCategory, UploadErrorCode

    if len(content) > limits.max_file_size_bytes:
        raise AppError(
            code=UploadErrorCode.FILE_TOO_LARGE.value,
            message="Размер файла превышает лимит парсера.",
            category=ErrorCategory.UPLOAD_VALIDATION,
            http_status=413,
            retryable=False,
        )
