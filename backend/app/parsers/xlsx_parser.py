"""Парсер XLSX: листы и ячейки без выполнения формул/макросов."""

from __future__ import annotations

from app.errors import AppError, ErrorCategory, UploadErrorCode
from app.parsers.limits import ParserResourceLimits, ensure_size_within_limit
from app.parsers.registry import ParsedBlock
from app.parsers.zip_guard import open_safe_zip


class XlsxParser:
    """Читает значения ячеек (data_only=False — формулы как текст, не исполняются)."""

    supported_mime_types = ("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",)

    def __init__(self, limits: ParserResourceLimits) -> None:
        self._limits = limits

    def parse(self, content: bytes, *, mime_type: str, source_name: str) -> list[ParsedBlock]:
        """Разбирает каждый лист; ошибка листа изолируется."""
        ensure_size_within_limit(content, self._limits)
        archive = open_safe_zip(content, self._limits)
        archive.close()

        try:
            from io import BytesIO

            from openpyxl import load_workbook
        except ImportError as exc:  # pragma: no cover
            raise AppError(
                code="PARSER_DEPENDENCY_MISSING",
                message="Пакет openpyxl не установлен.",
                category=ErrorCategory.INFRASTRUCTURE,
                http_status=500,
                retryable=False,
            ) from exc

        try:
            workbook = load_workbook(filename=BytesIO(content), data_only=False, read_only=True)
        except Exception as exc:  # noqa: BLE001
            raise AppError(
                code=UploadErrorCode.INVALID_FILE.value,
                message="Не удалось разобрать XLSX.",
                category=ErrorCategory.UPLOAD_VALIDATION,
                http_status=400,
                retryable=False,
            ) from exc

        blocks: list[ParsedBlock] = []
        try:
            for sheet in workbook.worksheets:
                sheet_name = sheet.title
                try:
                    row_count = 0
                    for row in sheet.iter_rows(values_only=False):
                        row_count += 1
                        if row_count > self._limits.max_xlsx_rows_per_sheet:
                            raise AppError(
                                code=UploadErrorCode.INVALID_FILE.value,
                                message=f"Лист '{sheet_name}' превышает лимит строк.",
                                category=ErrorCategory.UPLOAD_VALIDATION,
                                http_status=400,
                                retryable=False,
                            )
                        for cell in row:
                            if cell.value is None:
                                continue
                            raw = str(cell.value)
                            blocks.append(
                                ParsedBlock(
                                    block_family="table",
                                    block_type="cell",
                                    source_locator=(f"{source_name}:sheet={sheet_name}:cell={cell.coordinate}"),
                                    raw_content=raw,
                                    metadata={
                                        "mime_type": mime_type,
                                        "sheet": sheet_name,
                                        "coordinate": cell.coordinate,
                                        "data_type": cell.data_type or "",
                                        "extraction_route": "DETERMINISTIC",
                                    },
                                )
                            )
                except AppError:
                    raise
                except Exception as sheet_exc:  # noqa: BLE001
                    blocks.append(
                        ParsedBlock(
                            block_family="table",
                            block_type="sheet_error",
                            source_locator=f"{source_name}:sheet={sheet_name}",
                            raw_content="",
                            metadata={"error": str(sheet_exc)[:500], "isolated": "true"},
                        )
                    )
        finally:
            workbook.close()
        return blocks
