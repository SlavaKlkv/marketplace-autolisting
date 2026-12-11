"""Серверная проверка сигнатуры файла и сопоставление с заявленным MIME."""

from __future__ import annotations

from app.errors import AppError, ErrorCategory, UploadErrorCode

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


def sniff_format(content: bytes, declared_mime: str | None) -> tuple[str, str]:
    """Возвращает (format_code, detected_mime) или отклоняет несовместимый файл."""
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
                # Для ZIP_OFFICE допускаем любой из office MIME
                if format_code != "ZIP_OFFICE" or declared not in allowed_mimes:
                    if format_code != "ZIP_OFFICE":
                        raise AppError(
                            code=UploadErrorCode.UNSUPPORTED_FORMAT.value,
                            message="Сигнатура файла не соответствует заявленному MIME.",
                            category=ErrorCategory.UPLOAD_VALIDATION,
                            http_status=415,
                            retryable=False,
                        )
            detected = declared if declared in allowed_mimes else allowed_mimes[0]
            return format_code if format_code != "ZIP_OFFICE" else _office_format(declared), detected

    # Текстовые форматы без устойчивой бинарной сигнатуры
    if declared in {"text/plain", "text/csv", "application/csv"}:
        return ("TXT" if declared == "text/plain" else "CSV"), declared

    raise AppError(
        code=UploadErrorCode.UNSUPPORTED_FORMAT.value,
        message="Формат файла не распознан или не поддерживается.",
        category=ErrorCategory.UPLOAD_VALIDATION,
        http_status=415,
        retryable=False,
    )


def _office_format(declared: str) -> str:
    if "wordprocessingml" in declared:
        return "DOCX"
    if "presentationml" in declared:
        return "PPTX"
    if "spreadsheetml" in declared:
        return "XLSX"
    return "DOCX"
