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
    """Сохраняет строки/столбцы и исходный порядок без угадывания разделителя при неоднозначности."""

    supported_mime_types = ("text/csv", "application/csv")

    def __init__(self, limits: ParserResourceLimits, *, encoding: str | None = None) -> None:
        self._limits = limits
        self._encoding = encoding

    def parse(self, content: bytes, *, mime_type: str, source_name: str) -> list[ParsedBlock]:
        """Разбирает CSV в блоки строк с локатором row/col."""
        ensure_size_within_limit(content, self._limits)
        text, used_encoding = decode_csv_bytes(content, encoding=self._encoding)
        sample = text[:4096]
        try:
            dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
        except csv.Error:
            dialect = csv.excel

        reader = csv.reader(StringIO(text), dialect)
        blocks: list[ParsedBlock] = []
        for row_idx, row in enumerate(reader):
            if row_idx >= self._limits.max_csv_rows:
                raise AppError(
                    code=UploadErrorCode.INVALID_FILE.value,
                    message="CSV превышает лимит числа строк.",
                    category=ErrorCategory.UPLOAD_VALIDATION,
                    http_status=400,
                    retryable=False,
                )
            for col_idx, cell in enumerate(row):
                blocks.append(
                    ParsedBlock(
                        block_family="table",
                        block_type="cell",
                        source_locator=f"{source_name}:row={row_idx}:col={col_idx}",
                        raw_content=cell,
                        metadata={
                            "mime_type": mime_type,
                            "encoding": used_encoding,
                            "delimiter": getattr(dialect, "delimiter", ","),
                            "row": str(row_idx),
                            "col": str(col_idx),
                        },
                    )
                )
        return blocks
