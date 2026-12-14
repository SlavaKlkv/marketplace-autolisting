"""Разрешённые форматы входных материалов и разбор расширения/MIME на этапе загрузки."""

from __future__ import annotations

from pathlib import Path

from app.errors import AppError, ErrorCategory, UploadErrorCode
from app.schemas.enums import SupportedSourceFormat

# Канонический MIME для каждого SupportedSourceFormat (для pre-signed и sniff).
FORMAT_TO_MIME: dict[str, str] = {
    SupportedSourceFormat.PDF.value: "application/pdf",
    SupportedSourceFormat.DOCX.value: ("application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
    SupportedSourceFormat.PPTX.value: ("application/vnd.openxmlformats-officedocument.presentationml.presentation"),
    SupportedSourceFormat.JPEG.value: "image/jpeg",
    SupportedSourceFormat.PNG.value: "image/png",
    SupportedSourceFormat.TIFF.value: "image/tiff",
    SupportedSourceFormat.WEBP.value: "image/webp",
    SupportedSourceFormat.TXT.value: "text/plain",
    SupportedSourceFormat.CSV.value: "text/csv",
    SupportedSourceFormat.XLSX.value: ("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
}

# Синонимы расширений → код формата из SupportedSourceFormat.
_EXTENSION_TO_FORMAT: dict[str, str] = {
    "pdf": SupportedSourceFormat.PDF.value,
    "docx": SupportedSourceFormat.DOCX.value,
    "pptx": SupportedSourceFormat.PPTX.value,
    "jpg": SupportedSourceFormat.JPEG.value,
    "jpeg": SupportedSourceFormat.JPEG.value,
    "png": SupportedSourceFormat.PNG.value,
    "tif": SupportedSourceFormat.TIFF.value,
    "tiff": SupportedSourceFormat.TIFF.value,
    "webp": SupportedSourceFormat.WEBP.value,
    "txt": SupportedSourceFormat.TXT.value,
    "csv": SupportedSourceFormat.CSV.value,
    "xlsx": SupportedSourceFormat.XLSX.value,
}

_OFFICE_FORMATS = frozenset(
    {
        SupportedSourceFormat.DOCX.value,
        SupportedSourceFormat.PPTX.value,
        SupportedSourceFormat.XLSX.value,
    }
)


def format_from_filename(filename: str | None) -> str | None:
    """Возвращает код формата по расширению имени файла или None."""
    if not filename:
        return None
    suffix = Path(filename).suffix.lower().lstrip(".")
    if not suffix:
        return None
    return _EXTENSION_TO_FORMAT.get(suffix)


def mime_for_format(format_code: str) -> str | None:
    """Канонический MIME для кода формата."""
    return FORMAT_TO_MIME.get(format_code.upper())


def resolve_upload_mime(*, filename: str, declared_mime: str | None) -> tuple[str, str]:
    """
    Определяет (format_code, mime) по имени файла и заявленному MIME.

    Расширение — источник истины для allowlist на этапе сессии загрузки
    (как проверка формата фото до записи в storage).
    """
    format_code = format_from_filename(filename)
    if format_code is None:
        raise AppError(
            code=UploadErrorCode.UNSUPPORTED_FORMAT.value,
            message="Формат файла не поддерживается.",
            category=ErrorCategory.UPLOAD_VALIDATION,
            http_status=415,
            retryable=False,
        )
    expected_mime = FORMAT_TO_MIME[format_code]
    declared = (declared_mime or "").strip().lower()
    if declared in {"", "application/octet-stream"}:
        return format_code, expected_mime
    if declared == expected_mime:
        return format_code, expected_mime
    if declared == "application/csv" and format_code == SupportedSourceFormat.CSV.value:
        return format_code, "text/csv"
    # Несовпадение заявленного MIME с расширением — отклоняем сразу.
    raise AppError(
        code=UploadErrorCode.UNSUPPORTED_FORMAT.value,
        message="Заявленный MIME не соответствует расширению файла.",
        category=ErrorCategory.UPLOAD_VALIDATION,
        http_status=415,
        retryable=False,
    )


def office_format_from_filename(filename: str | None) -> str | None:
    """Для ZIP/OOXML возвращает DOCX/PPTX/XLSX по расширению, иначе None."""
    format_code = format_from_filename(filename)
    if format_code in _OFFICE_FORMATS:
        return format_code
    return None
