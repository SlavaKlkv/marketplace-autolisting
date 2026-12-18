"""Детерминированный парсер CSV (UTF-8 / BOM / GB18030 / GBK)."""

from __future__ import annotations

import csv
from io import StringIO

from app.errors import AppError, ErrorCategory, UploadErrorCode
from app.parsers.limits import ParserResourceLimits, ensure_size_within_limit
from app.parsers.registry import ParsedBlock


def decode_csv_bytes(content: bytes, *, encoding: str | None = None) -> tuple[str, str]:
    """Декодирует CSV: UTF-8/BOM по умолчанию; GB18030/GBK только при явном encoding."""
    if encoding:
        normalized = encoding.lower().replace("_", "-")
        if normalized not in {"utf-8", "utf-8-sig", "gb18030", "gbk"}:
            raise AppError(
                code=UploadErrorCode.INVALID_FILE.value,
                message=f"Кодировка CSV '{encoding}' не поддерживается.",
                category=ErrorCategory.UPLOAD_VALIDATION,
                http_status=400,
                retryable=False,
            )
        return content.decode(normalized), normalized

    if content.startswith(b"\xef\xbb\xbf"):
        return content.decode("utf-8-sig"), "utf-8-sig"
    try:
        return content.decode("utf-8"), "utf-8"
    except UnicodeDecodeError as exc:
        raise AppError(
            code=UploadErrorCode.INVALID_FILE.value,
            message="Неоднозначная кодировка CSV: укажите encoding явно (gb18030/gbk).",
            category=ErrorCategory.UPLOAD_VALIDATION,
            http_status=400,
            retryable=False,
        ) from exc


class CsvParser:
    """Сохраняет строки/столбцы и исходный порядок; пустые строки пропускает с флагом."""

    supported_mime_types = ("text/csv", "application/csv")

    def __init__(self, limits: ParserResourceLimits, *, encoding: str | None = None) -> None:
        self._limits = limits
        self._encoding = encoding

    def parse(self, content: bytes, *, mime_type: str, source_name: str) -> list[ParsedBlock]:
        """Разбирает CSV в блоки ячеек с локатором row/col и метаданными строки."""
        ensure_size_within_limit(content, self._limits)
        text, used_encoding = decode_csv_bytes(content, encoding=self._encoding)
        sample = text[:4096]
        delimiter = _detect_delimiter(sample)
        reader = csv.reader(StringIO(text), delimiter=delimiter)
        rows = list(reader)
        if len(rows) > self._limits.max_csv_rows:
            raise AppError(
                code=UploadErrorCode.INVALID_FILE.value,
                message="CSV превышает лимит числа строк.",
                category=ErrorCategory.UPLOAD_VALIDATION,
                http_status=400,
                retryable=False,
            )

        expected_cols = max((len(row) for row in rows), default=0)
        role_hint = _guess_csv_role(source_name, rows)
        header_idx = _detect_header_row_index(rows)
        blocks: list[ParsedBlock] = []
        for row_idx, row in enumerate(rows):
            if not any(cell.strip() for cell in row):
                blocks.append(
                    ParsedBlock(
                        block_family="table",
                        block_type="empty_row",
                        source_locator=f"{source_name}:row={row_idx}",
                        raw_content="",
                        metadata={
                            "mime_type": mime_type,
                            "encoding": used_encoding,
                            "delimiter": delimiter,
                            "row": str(row_idx),
                            "skipped": "true",
                            "sheet_role_hint": role_hint,
                        },
                    )
                )
                continue

            is_header = row_idx == header_idx
            ragged = len(row) != expected_cols
            for col_idx, cell in enumerate(row):
                blocks.append(
                    ParsedBlock(
                        block_family="table",
                        block_type="header_cell" if is_header else "cell",
                        source_locator=f"{source_name}:row={row_idx}:col={col_idx}",
                        raw_content=cell,
                        metadata={
                            "mime_type": mime_type,
                            "encoding": used_encoding,
                            "delimiter": delimiter,
                            "row": str(row_idx),
                            "col": str(col_idx),
                            "is_header_row": "true" if is_header else "false",
                            "ragged_row": "true" if ragged else "false",
                            "expected_cols": str(expected_cols),
                            "sheet_role_hint": role_hint,
                            "extraction_route": "DETERMINISTIC",
                        },
                    )
                )
        return blocks


def _detect_delimiter(sample: str) -> str:
    """Выбирает разделитель по частоте в выборке; при ничьей — Sniffer, иначе запятая."""
    candidates = (",", ";", "\t", "|")
    counts = {delim: sample.count(delim) for delim in candidates}
    best_delim, best_count = max(counts.items(), key=lambda item: item[1])
    if best_count > 0:
        return best_delim
    try:
        return csv.Sniffer().sniff(sample, delimiters="".join(candidates)).delimiter
    except csv.Error:
        return ","


def _detect_header_row_index(rows: list[list[str]]) -> int:
    """Номер строки шапки: 0 обычно, но в CSV без заголовков шапки нет (возвращает -1).

    Если первая строка выглядит как данные (число в колонке, повтор кода в соседних
    строках), она не шапка — иначе `extract_rows` возьмёт её вместо реальных товаров
    и все строки склеятся в одну. `-1` означает «шапки нет»: первая строка станет
    обычной строкой товара.
    """
    if not rows:
        return 0
    first = [cell.strip() for cell in rows[0]]
    if not any(first):
        return 0
    if any(_looks_like_number(cell) for cell in first if cell):
        return -1
    # Строка, полностью повторяющая другую строку данных, — не уникальная шапка.
    if len(rows) > 1 and first == [cell.strip() for cell in rows[1]]:
        return -1
    return 0


def _looks_like_number(text: str) -> bool:
    """Похоже ли значение на число/цену (шапка таблицы так почти не выглядит)."""
    normalized = text.replace(" ", "").replace("\u00a0", "").replace(",", ".").lstrip("$€£¥₽")
    if not normalized:
        return False
    try:
        float(normalized)
    except ValueError:
        return False
    return True


def _guess_csv_role(source_name: str, rows: list[list[str]]) -> str:
    """Эвристика роли файла: каталог vs прайс-лист по имени и заголовкам."""
    lowered_name = source_name.lower()
    header = " ".join(rows[0]).lower() if rows else ""
    blob = f"{lowered_name} {header}"
    if any(token in blob for token in ("price", "прайс", "цен", "price_list")):
        return "price_list"
    if any(token in blob for token in ("catalog", "каталог", "sku", "товар", "product")):
        return "catalog"
    return "unknown"
