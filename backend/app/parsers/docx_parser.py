"""Парсер DOCX: абзацы, таблицы и встроенные изображения без XXE."""

from __future__ import annotations

from io import BytesIO

from app.errors import AppError, ErrorCategory, UploadErrorCode
from app.parsers.limits import ParserResourceLimits, ensure_size_within_limit
from app.parsers.registry import ParsedBlock
from app.parsers.zip_guard import open_safe_zip


class DocxParser:
    """Извлекает структурные блоки DOCX через python-docx с сохранением порядка body."""

    supported_mime_types = ("application/vnd.openxmlformats-officedocument.wordprocessingml.document",)

    def __init__(self, limits: ParserResourceLimits) -> None:
        self._limits = limits

    def parse(self, content: bytes, *, mime_type: str, source_name: str) -> list[ParsedBlock]:
        """Разбирает DOCX; ZIP проверяется до открытия python-docx."""
        ensure_size_within_limit(content, self._limits)
        archive = open_safe_zip(content, self._limits)
        archive.close()

        try:
            from docx import Document
            from docx.oxml.ns import qn
            from docx.table import Table
            from docx.text.paragraph import Paragraph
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
        paragraph_index = 0
        table_index = 0
        for child in document.element.body.iterchildren():
            if child.tag == qn("w:p"):
                paragraph = Paragraph(child, document)
                text = paragraph.text.strip()
                if text:
                    raw_style = paragraph.style.name if paragraph.style is not None else ""
                    style_name = raw_style or ""
                    is_heading = style_name.lower().startswith("heading")
                    blocks.append(
                        ParsedBlock(
                            block_family="text",
                            block_type="heading" if is_heading else "paragraph",
                            source_locator=f"{source_name}:paragraph={paragraph_index}",
                            raw_content=text,
                            metadata={
                                "mime_type": mime_type,
                                "style": style_name,
                                "extraction_route": "DETERMINISTIC",
                            },
                        )
                    )
                paragraph_index += 1
            elif child.tag == qn("w:tbl"):
                table = Table(child, document)
                for row_index, row in enumerate(table.rows):
                    for col_index, cell in enumerate(row.cells):
                        cell_text = cell.text.strip()
                        if not cell_text:
                            continue
                        blocks.append(
                            ParsedBlock(
                                block_family="table",
                                block_type="header_cell" if row_index == 0 else "cell",
                                source_locator=(f"{source_name}:table={table_index}:row={row_index}:col={col_index}"),
                                raw_content=cell_text,
                                metadata={
                                    "mime_type": mime_type,
                                    "is_header_row": "true" if row_index == 0 else "false",
                                    "extraction_route": "DETERMINISTIC",
                                },
                            )
                        )
                table_index += 1
        return blocks
