"""Потоковый парсер XLSX (read_only=True, data_only=True) с детектом по magic bytes."""

from __future__ import annotations

from io import BytesIO

from app.errors import AppError, ErrorCategory, UploadErrorCode
from app.parsers.limits import ParserResourceLimits, ensure_size_within_limit
from app.parsers.registry import ParsedBlock
from app.parsers.zip_guard import open_safe_zip


def is_xlsx_magic_bytes(content: bytes) -> bool:
    """Проверяет ZIP/OOXML сигнатуру (`PK`) в начале файла."""
    return len(content) >= 2 and content[:2] == b"PK"


def parse_xlsx_streaming(
    content: bytes,
    *,
    limits: ParserResourceLimits,
    mime_type: str,
    source_name: str,
    max_rows_per_sheet: int = 5000,
) -> list[ParsedBlock]:
    """Потоково читает XLSX в режиме `read_only=True, data_only=True` и сериализует строки в `Header: Value`."""
    ensure_size_within_limit(content, limits)
    if not is_xlsx_magic_bytes(content):
        raise AppError(
            code=UploadErrorCode.INVALID_FILE.value,
            message="Файл не имеет корректной сигнатуры XLSX (PK).",
            category=ErrorCategory.UPLOAD_VALIDATION,
            http_status=400,
            retryable=False,
        )
    archive = open_safe_zip(content, limits)
    archive.close()

    from openpyxl import load_workbook
    from openpyxl.utils import get_column_letter

    workbook = load_workbook(filename=BytesIO(content), read_only=True, data_only=True)
    blocks: list[ParsedBlock] = []
    try:
        for sheet in workbook.worksheets:
            headers: list[str] = []
            lines: list[str] = []
            for row_idx, row in enumerate(sheet.iter_rows(values_only=True), start=1):
                if row_idx > max_rows_per_sheet:
                    break
                values = [str(cell).strip() if cell is not None else "" for cell in row]
                if not any(values):
                    continue
                if not headers:
                    headers = [val or get_column_letter(i + 1) for i, val in enumerate(values)]
                    continue
                pairs: list[str] = []
                for col_idx, val in enumerate(values):
                    if not val:
                        continue
                    header = headers[col_idx] if col_idx < len(headers) else get_column_letter(col_idx + 1)
                    pairs.append(f"{header}: {val}")
                if pairs:
                    lines.append(" | ".join(pairs))

            if lines:
                blocks.append(
                    ParsedBlock(
                        block_family="sheet",
                        block_type="xlsx_streaming_sheet",
                        source_locator=f"{source_name}:sheet={sheet.title}",
                        raw_content="\n".join(lines),
                        metadata={
                            "mime_type": mime_type,
                            "sheet_name": sheet.title,
                            "streaming": "true",
                            "rows_count": str(len(lines)),
                        },
                    )
                )
    finally:
        workbook.close()
    return blocks
