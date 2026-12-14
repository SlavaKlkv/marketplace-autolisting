"""Парсер XLSX: листы и ячейки без выполнения формул/макросов."""

from __future__ import annotations

from io import BytesIO

from app.errors import AppError, ErrorCategory, UploadErrorCode
from app.parsers.limits import ParserResourceLimits, ensure_size_within_limit
from app.parsers.registry import ParsedBlock
from app.parsers.xlsx_streaming import parse_xlsx_streaming
from app.parsers.zip_guard import open_safe_zip


class XlsxParser:
    """Читает значения ячеек; формулы не исполняются, крупные книги читаются потоково."""

    supported_mime_types = ("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",)

    def __init__(self, limits: ParserResourceLimits, *, streaming_threshold_bytes: int = 5 * 1024 * 1024) -> None:
        self._limits = limits
        self._streaming_threshold_bytes = max(1, streaming_threshold_bytes)

    def parse(self, content: bytes, *, mime_type: str, source_name: str) -> list[ParsedBlock]:
        """Разбирает каждый лист; при превышении порога размера переключается в потоковый режим."""
        ensure_size_within_limit(content, self._limits)
        if len(content) >= self._streaming_threshold_bytes:
            return parse_xlsx_streaming(
                content,
                limits=self._limits,
                mime_type=mime_type,
                source_name=source_name,
            )
        archive = open_safe_zip(content, self._limits)
        archive.close()

        try:
            from openpyxl import load_workbook
            from openpyxl.utils import get_column_letter
        except ImportError as exc:  # pragma: no cover
            raise AppError(
                code="PARSER_DEPENDENCY_MISSING",
                message="Пакет openpyxl не установлен.",
                category=ErrorCategory.INFRASTRUCTURE,
                http_status=500,
                retryable=False,
            ) from exc

        try:
            # read_only=False нужен для merged_cells и row_dimensions.hidden
            workbook = load_workbook(filename=BytesIO(content), data_only=False, read_only=False)
        except Exception as exc:  # noqa: BLE001
            raise AppError(
                code=UploadErrorCode.INVALID_FILE.value,
                message="Не удалось разобрать XLSX.",
                category=ErrorCategory.UPLOAD_VALIDATION,
                http_status=400,
                retryable=False,
            ) from exc

        cached_values: dict[tuple[str, str], object] = {}
        try:
            data_only_wb = load_workbook(filename=BytesIO(content), data_only=True, read_only=True)
        except Exception:  # noqa: BLE001
            data_only_wb = None
        else:
            try:
                for sheet in data_only_wb.worksheets:
                    for row in sheet.iter_rows(values_only=False):
                        for cell in row:
                            if cell.value is not None:
                                cached_values[(sheet.title, cell.coordinate)] = cell.value
            finally:
                data_only_wb.close()

        blocks: list[ParsedBlock] = []
        try:
            for sheet_index, sheet in enumerate(workbook.worksheets):
                sheet_name = sheet.title
                sheet_state = getattr(sheet, "sheet_state", "visible") or "visible"
                try:
                    merge_map = _build_merge_map(sheet)
                    role_hint = _guess_sheet_role(sheet_name)
                    blocks.append(
                        ParsedBlock(
                            block_family="table",
                            block_type="sheet_summary",
                            source_locator=f"{source_name}:sheet={sheet_name}",
                            raw_content="",
                            metadata={
                                "mime_type": mime_type,
                                "sheet": sheet_name,
                                "sheet_index": str(sheet_index),
                                "sheet_state": str(sheet_state),
                                "hidden_sheet": "true" if sheet_state != "visible" else "false",
                                "sheet_role_hint": role_hint,
                                "max_row": str(sheet.max_row or 0),
                                "max_col": str(sheet.max_column or 0),
                                "merged_ranges": ",".join(sorted(merge_map.values())),
                                "extraction_route": "DETERMINISTIC",
                            },
                        )
                    )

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
                        row_hidden = bool(sheet.row_dimensions[row_count].hidden)
                        for cell in row:
                            if cell.value is None:
                                continue
                            coordinate = cell.coordinate
                            col_letter = get_column_letter(cell.column)
                            col_hidden = bool(sheet.column_dimensions[col_letter].hidden)
                            merge_range = merge_map.get(coordinate, "")
                            is_formula = cell.data_type == "f" or (
                                isinstance(cell.value, str) and str(cell.value).startswith("=")
                            )
                            cached = cached_values.get((sheet_name, coordinate))
                            metadata = {
                                "mime_type": mime_type,
                                "sheet": sheet_name,
                                "sheet_index": str(sheet_index),
                                "sheet_state": str(sheet_state),
                                "coordinate": coordinate,
                                "data_type": cell.data_type or "",
                                "hidden_row": "true" if row_hidden else "false",
                                "hidden_col": "true" if col_hidden else "false",
                                "merged_range": merge_range,
                                "is_merged_header": ("true" if merge_range and cell.row == 1 else "false"),
                                "sheet_role_hint": role_hint,
                                "extraction_route": "DETERMINISTIC",
                            }
                            if is_formula:
                                metadata["formula"] = str(cell.value)
                                if cached is not None and not (isinstance(cached, str) and cached.startswith("=")):
                                    metadata["cached_value"] = str(cached)
                            blocks.append(
                                ParsedBlock(
                                    block_family="table",
                                    block_type="cell",
                                    source_locator=(f"{source_name}:sheet={sheet_name}:cell={coordinate}"),
                                    raw_content=str(cell.value),
                                    metadata=metadata,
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


def _build_merge_map(sheet: object) -> dict[str, str]:
    """Строит карту coordinate → merge range (например A1 → A1:C1)."""
    result: dict[str, str] = {}
    merged_ranges = getattr(sheet, "merged_cells", None)
    if merged_ranges is None:
        return result
    ranges = getattr(merged_ranges, "ranges", ())
    for merged in ranges:
        range_str = str(merged)
        for row in sheet.iter_rows(  # type: ignore[attr-defined]
            min_row=merged.min_row,
            max_row=merged.max_row,
            min_col=merged.min_col,
            max_col=merged.max_col,
        ):
            for cell in row:
                result[cell.coordinate] = range_str
    return result


def _guess_sheet_role(sheet_name: str) -> str:
    """Грубая эвристика роли листа для CatalogProfile / последующей сегментации."""
    lowered = sheet_name.strip().lower()
    price_tokens = ("price", "прайс", "цен", "prices", "price_list", "прайс-лист")
    catalog_tokens = ("catalog", "каталог", "products", "товар", "sku", "items")
    if any(token in lowered for token in price_tokens):
        return "price_list"
    if any(token in lowered for token in catalog_tokens):
        return "catalog"
    return "unknown"
