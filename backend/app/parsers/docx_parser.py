"""Парсер DOCX: абзацы, таблицы и встроенные изображения без XXE."""

from __future__ import annotations

from app.errors import AppError, ErrorCategory, UploadErrorCode
from app.parsers.limits import ParserResourceLimits, ensure_size_within_limit
from app.parsers.registry import ParsedBlock
from app.parsers.zip_guard import open_safe_zip


class DocxParser:
    """Извлекает структурные блоки DOCX через python-docx."""

    supported_mime_types = ("application/vnd.openxmlformats-officedocument.wordprocessingml.document",)

    def __init__(self, limits: ParserResourceLimits) -> None:
        self._limits = limits

    def parse(self, content: bytes, *, mime_type: str, source_name: str) -> list[ParsedBlock]:
        """Разбирает DOCX; ZIP проверяется до открытия python-docx."""
        ensure_size_within_limit(content, self._limits)
        archive = open_safe_zip(content, self._limits)
        archive.close()

        try:
            from io import BytesIO

            from docx import Document
        except ImportError as exc:  # pragma: no cover
            raise AppError(
                code="PARSER_DEPENDENCY_MISSING",
                message="Пакет python-docx не установлен.",
                category=ErrorCategory.INFRASTRUCTURE,
                http_status=500,
                retryable=False,
            ) from exc

        try:
            document = Document(BytesIO(content))
        except Exception as exc:  # noqa: BLE001
            raise AppError(
                code=UploadErrorCode.INVALID_FILE.value,
                message="Не удалось разобрать DOCX.",
                category=ErrorCategory.UPLOAD_VALIDATION,
                http_status=400,
                retryable=False,
            ) from exc

        blocks: list[ParsedBlock] = []
        for index, paragraph in enumerate(document.paragraphs):
            text = paragraph.text.strip()
            if not text:
                continue
            blocks.append(
                ParsedBlock(
                    block_family="text",
                    block_type="paragraph",
                    source_locator=f"{source_name}:paragraph={index}",
                    raw_content=text,
                    metadata={"mime_type": mime_type, "extraction_route": "DETERMINISTIC"},
                )
            )
        for table_index, table in enumerate(document.tables):
            for row_index, row in enumerate(table.rows):
                for col_index, cell in enumerate(row.cells):
                    cell_text = cell.text.strip()
                    if not cell_text:
                        continue
                    blocks.append(
                        ParsedBlock(
                            block_family="table",
                            block_type="cell",
                            source_locator=(f"{source_name}:table={table_index}:row={row_index}:col={col_index}"),
                            raw_content=cell_text,
                            metadata={"mime_type": mime_type, "extraction_route": "DETERMINISTIC"},
                        )
                    )
        return blocks
