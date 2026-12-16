"""Серверная проверка сигнатуры файла и сопоставление с заявленным MIME."""

from __future__ import annotations

from app.errors import AppError, ErrorCategory, UploadErrorCode
from app.services.source_formats import (
    FORMAT_TO_MIME,
    format_from_filename,
    mime_for_format,
    office_format_from_filename,
)

_SIGNATURE_RULES: tuple[tuple[bytes, str, tuple[str, ...]], ...] = (
    (b"%PDF", "PDF", ("application/pdf",)),
    (b"\xff\xd8\xff", "JPEG", ("image/jpeg",)),
    (b"\x89PNG\r\n\x1a\n", "PNG", ("image/png",)),
    (b"II*\x00", "TIFF", ("image/tiff",)),
    (b"MM\x00*", "TIFF", ("image/tiff",)),
    (
        b"PK\x03\x04",
        "ZIP_OFFICE",
        (
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            "application/vnd.openxmlformats-officedocument.presentationml.presentation",
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        ),
    ),
)


def sniff_format(
    content: bytes,
    declared_mime: str | None,
    *,
    filename: str | None = None,
) -> tuple[str, str]:
    """Возвращает (format_code, detected_mime) или отклоняет несовместимый файл.

    `filename` уточняет текстовые форматы без magic bytes и подтип OOXML (DOCX/PPTX/XLSX),
    когда заявленный MIME пуст или `application/octet-stream`.
    """
    if not content:
        raise AppError(
            code=UploadErrorCode.INVALID_FILE.value,
            message="Пустой файл недопустим.",
            category=ErrorCategory.UPLOAD_VALIDATION,
            http_status=400,
            retryable=False,
        )

    declared = (declared_mime or "").strip().lower()
    if content.startswith(b"RIFF") and len(content) >= 12 and content[8:12] == b"WEBP":
        if declared and declared not in {"image/webp", "application/octet-stream"}:
            raise AppError(
                code=UploadErrorCode.UNSUPPORTED_FORMAT.value,
                message="Сигнатура WEBP не соответствует заявленному MIME.",
                category=ErrorCategory.UPLOAD_VALIDATION,
                http_status=415,
                retryable=False,
            )
        return "WEBP", "image/webp"

    for signature, format_code, allowed_mimes in _SIGNATURE_RULES:
        if content.startswith(signature):
            if declared and declared not in allowed_mimes and declared != "application/octet-stream":
                if format_code != "ZIP_OFFICE" or declared not in allowed_mimes:
                    if format_code != "ZIP_OFFICE":
                        raise AppError(
                            code=UploadErrorCode.UNSUPPORTED_FORMAT.value,
                            message="Сигнатура файла не соответствует заявленному MIME.",
                            category=ErrorCategory.UPLOAD_VALIDATION,
                            http_status=415,
                            retryable=False,
                        )
            if format_code == "ZIP_OFFICE":
                return _resolve_office_format(declared, filename), _resolve_office_mime(declared, filename)
            detected = declared if declared in allowed_mimes else allowed_mimes[0]
            return format_code, detected

    # Текстовые форматы без устойчивой бинарной сигнатуры — MIME или расширение.
    text_format = _resolve_text_format(declared, filename)
    if text_format is not None:
        mime = mime_for_format(text_format) or declared or "text/plain"
        if text_format == "CSV" and declared == "application/csv":
            mime = "text/csv"
        return text_format, mime

    raise AppError(
        code=UploadErrorCode.UNSUPPORTED_FORMAT.value,
        message="Формат файла не распознан или не поддерживается.",
        category=ErrorCategory.UPLOAD_VALIDATION,
        http_status=415,
        retryable=False,
    )


def _resolve_text_format(declared: str, filename: str | None) -> str | None:
    if declared in {"text/plain", "text/csv", "application/csv"}:
        return "TXT" if declared == "text/plain" else "CSV"
    by_name = format_from_filename(filename)
    if by_name in {"TXT", "CSV"}:
        return by_name
    return None


def _resolve_office_format(declared: str, filename: str | None) -> str:
    if "wordprocessingml" in declared:
        return "DOCX"
    if "presentationml" in declared:
        return "PPTX"
    if "spreadsheetml" in declared:
        return "XLSX"
    by_name = office_format_from_filename(filename)
    if by_name is not None:
        return by_name
    return "DOCX"


def _resolve_office_mime(declared: str, filename: str | None) -> str:
    format_code = _resolve_office_format(declared, filename)
    if declared in FORMAT_TO_MIME.values():
        return declared
    return FORMAT_TO_MIME[format_code]
