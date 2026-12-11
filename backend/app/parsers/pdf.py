"""Детерминированный парсер PDF через PyMuPDF (текстовый слой и страницы)."""

from __future__ import annotations

from app.errors import AppError, ErrorCategory, UploadErrorCode
from app.parsers.limits import ParserResourceLimits, ensure_size_within_limit
from app.parsers.registry import ParsedBlock


class PdfParser:
    """Извлекает текст по страницам PDF с локатором page/N."""

    supported_mime_types = ("application/pdf",)

    def __init__(self, limits: ParserResourceLimits) -> None:
        self._limits = limits

    def parse(self, content: bytes, *, mime_type: str, source_name: str) -> list[ParsedBlock]:
        """Разбирает PDF; ошибка одной страницы изолируется в metadata, остальные продолжаются."""
        ensure_size_within_limit(content, self._limits)
        try:
            import pymupdf
        except ImportError as exc:  # pragma: no cover
            raise AppError(
                code="PARSER_DEPENDENCY_MISSING",
                message="Пакет PyMuPDF не установлен.",
                category=ErrorCategory.INFRASTRUCTURE,
                http_status=500,
                retryable=False,
            ) from exc

        try:
            document = pymupdf.open(stream=content, filetype="pdf")
        except Exception as exc:  # noqa: BLE001
            raise AppError(
                code=UploadErrorCode.INVALID_FILE.value,
                message="Не удалось открыть PDF.",
                category=ErrorCategory.UPLOAD_VALIDATION,
                http_status=400,
                retryable=False,
            ) from exc

        if document.is_encrypted:
            document.close()
            raise AppError(
                code=UploadErrorCode.PDF_ENCRYPTED.value,
                message="Зашифрованные PDF не поддерживаются.",
                category=ErrorCategory.UPLOAD_VALIDATION,
                http_status=400,
                retryable=False,
            )
        if document.page_count > self._limits.max_pdf_pages:
            document.close()
            raise AppError(
                code=UploadErrorCode.PDF_PAGE_LIMIT.value,
                message="PDF превышает лимит числа страниц.",
                category=ErrorCategory.UPLOAD_VALIDATION,
                http_status=400,
                retryable=False,
            )

        blocks: list[ParsedBlock] = []
        try:
            for page_index in range(document.page_count):
                locator = f"{source_name}:page={page_index + 1}"
                try:
                    page = document.load_page(page_index)
                    text = str(page.get_text("text") or "")
                    blocks.append(
                        ParsedBlock(
                            block_family="page",
                            block_type="pdf_page",
                            source_locator=locator,
                            raw_content=text,
                            metadata={
                                "mime_type": mime_type,
                                "page_number": str(page_index + 1),
                                "extraction_route": "DETERMINISTIC",
                            },
                        )
                    )
                except Exception as page_exc:  # noqa: BLE001
                    blocks.append(
                        ParsedBlock(
                            block_family="page",
                            block_type="pdf_page_error",
                            source_locator=locator,
                            raw_content="",
                            metadata={
                                "mime_type": mime_type,
                                "page_number": str(page_index + 1),
                                "error": str(page_exc)[:500],
                                "isolated": "true",
                            },
                        )
                    )
        finally:
            document.close()
        return blocks
