"""Защита от ZIP-bomb и чрезмерного числа членов архива (DOCX/PPTX/XLSX)."""

from __future__ import annotations

from io import BytesIO
import zipfile

from app.errors import AppError, ErrorCategory, UploadErrorCode
from app.parsers.limits import ParserResourceLimits


def open_safe_zip(content: bytes, limits: ParserResourceLimits) -> zipfile.ZipFile:
    """Открывает ZIP с проверкой числа членов и несжатого размера."""
    try:
        archive = zipfile.ZipFile(BytesIO(content))
    except zipfile.BadZipFile as exc:
        raise AppError(
            code=UploadErrorCode.INVALID_FILE.value,
            message="Архив документа повреждён или не является ZIP.",
            category=ErrorCategory.UPLOAD_VALIDATION,
            http_status=400,
            retryable=False,
        ) from exc

    infos = archive.infolist()
    if len(infos) > limits.max_zip_members:
        archive.close()
        raise AppError(
            code=UploadErrorCode.INVALID_FILE.value,
            message="Слишком много файлов внутри ZIP-контейнера документа.",
            category=ErrorCategory.UPLOAD_VALIDATION,
            http_status=400,
            retryable=False,
        )

    total_uncompressed = sum(max(info.file_size, 0) for info in infos)
    if total_uncompressed > limits.max_uncompressed_bytes:
        archive.close()
        raise AppError(
            code=UploadErrorCode.FILE_TOO_LARGE.value,
            message="Несжатый размер ZIP превышает допустимый лимит.",
            category=ErrorCategory.UPLOAD_VALIDATION,
            http_status=413,
            retryable=False,
        )
    return archive
