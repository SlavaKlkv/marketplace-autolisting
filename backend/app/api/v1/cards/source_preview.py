"""Детерминированный предпросмотр исходных файлов из S3 без использования ИИ."""

from __future__ import annotations

import csv
import io
from typing import Literal

from pydantic import BaseModel, Field

MAX_TABLE_ROWS = 200
MAX_TEXT_LINES = 400
MAX_DOC_SECTIONS = 100

TABLE_FORMATS: frozenset[str] = frozenset({"CSV", "TSV", "XLSX", "XLS"})
TEXT_FORMATS: frozenset[str] = frozenset({"TXT", "MD", "JSON", "XML"})
DOCUMENT_FORMATS: frozenset[str] = frozenset({"DOCX", "PPTX"})
IMAGE_FORMATS: frozenset[str] = frozenset({"JPEG", "JPG", "PNG", "WEBP", "TIFF", "GIF"})


class SourcePreviewTableRow(BaseModel):
    row_number: int
    cells: list[str]


class SourcePreviewSection(BaseModel):
    title: str | None = None
    paragraphs: list[str] = Field(default_factory=list)
    tables: list[list[list[str]]] = Field(default_factory=list)


class SourcePreviewDataResponse(BaseModel):
    kind: Literal["table", "text", "document", "pdf", "image"]
    filename: str
    source_format: str
    download_url: str
    media_url: str | None = None
    sheets: list[str] = Field(default_factory=list)
    active_sheet: str | None = None
    headers: list[str] = Field(default_factory=list)
    rows: list[SourcePreviewTableRow] = Field(default_factory=list)
    total_rows: int = 0
    highlight_row: int | None = None
    lines: list[str] = Field(default_factory=list)
    total_lines: int = 0
    sections: list[SourcePreviewSection] = Field(default_factory=list)
    truncated: bool = False


def _decode_text_bytes(data: bytes) -> str:
    """Декодирует текстовый файл с приоритетом UTF-8 и безопасным fallback."""
    for encoding in ("utf-8-sig", "utf-8", "cp1251", "latin-1"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def _slice_table_rows(
    all_rows: list[tuple[int, list[str]]],
    highlight_row: int | None,
) -> tuple[list[SourcePreviewTableRow], bool]:
    """Выбирает окно до MAX_TABLE_ROWS строк вокруг highlight_row или с начала."""
    total = len(all_rows)
    if total <= MAX_TABLE_ROWS:
        return [SourcePreviewTableRow(row_number=num, cells=cells) for num, cells in all_rows], False

    start = 0
    if highlight_row is not None:
        target_idx = next((idx for idx, (num, _) in enumerate(all_rows) if num == highlight_row), None)
        if target_idx is not None:
            start = max(0, target_idx - MAX_TABLE_ROWS // 2)
            if start + MAX_TABLE_ROWS > total:
                start = max(0, total - MAX_TABLE_ROWS)
    sliced = all_rows[start : start + MAX_TABLE_ROWS]
    return [SourcePreviewTableRow(row_number=num, cells=cells) for num, cells in sliced], True


def _build_csv_preview(
    data: bytes,
    *,
    filename: str,
    source_format: str,
    download_url: str,
    highlight_row: int | None,
) -> SourcePreviewDataResponse:
    text = _decode_text_bytes(data)
    delimiter = "\t" if source_format == "TSV" else ","
    if source_format != "TSV":
        sample = text[:4096]
        try:
            dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
            delimiter = dialect.delimiter
        except csv.Error:
            delimiter = ";" if sample.count(";") > sample.count(",") else ","

    reader = csv.reader(io.StringIO(text), delimiter=delimiter)
    parsed = [row for row in reader]
    if not parsed:
        return SourcePreviewDataResponse(
            kind="table",
            filename=filename,
            source_format=source_format,
            download_url=download_url,
            highlight_row=highlight_row,
        )

    headers = [str(cell) for cell in parsed[0]]
    body_rows = [(idx + 2, [str(cell) for cell in row]) for idx, row in enumerate(parsed[1:])]
    rows, truncated = _slice_table_rows(body_rows, highlight_row)
    return SourcePreviewDataResponse(
        kind="table",
        filename=filename,
        source_format=source_format,
        download_url=download_url,
        headers=headers,
        rows=rows,
        total_rows=len(body_rows),
        highlight_row=highlight_row,
        truncated=truncated,
    )


def _build_xlsx_preview(
    data: bytes,
    *,
    filename: str,
    source_format: str,
    download_url: str,
    sheet: str | None,
    highlight_row: int | None,
) -> SourcePreviewDataResponse:
    import openpyxl

    workbook = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    try:
        sheets = list(workbook.sheetnames)
        if not sheets:
            return SourcePreviewDataResponse(
                kind="table",
                filename=filename,
                source_format=source_format,
                download_url=download_url,
                highlight_row=highlight_row,
            )
        active_sheet = sheet if sheet in sheets else sheets[0]
        ws = workbook[active_sheet]
        raw_rows: list[list[str]] = []
        for row in ws.iter_rows(values_only=True):
            raw_rows.append(["" if cell is None else str(cell) for cell in row])
    finally:
        workbook.close()

    if not raw_rows:
        return SourcePreviewDataResponse(
            kind="table",
            filename=filename,
            source_format=source_format,
            download_url=download_url,
            sheets=sheets,
            active_sheet=active_sheet,
            highlight_row=highlight_row,
        )

    headers = raw_rows[0]
    body_rows = [(idx + 2, row) for idx, row in enumerate(raw_rows[1:])]
    rows, truncated = _slice_table_rows(body_rows, highlight_row)
    return SourcePreviewDataResponse(
        kind="table",
        filename=filename,
        source_format=source_format,
        download_url=download_url,
        sheets=sheets,
        active_sheet=active_sheet,
        headers=headers,
        rows=rows,
        total_rows=len(body_rows),
        highlight_row=highlight_row,
        truncated=truncated,
    )


def _build_text_preview(
    data: bytes,
    *,
    filename: str,
    source_format: str,
    download_url: str,
) -> SourcePreviewDataResponse:
    text = _decode_text_bytes(data)
    all_lines = text.splitlines()
    truncated = len(all_lines) > MAX_TEXT_LINES
    return SourcePreviewDataResponse(
        kind="text",
        filename=filename,
        source_format=source_format,
        download_url=download_url,
        lines=all_lines[:MAX_TEXT_LINES],
        total_lines=len(all_lines),
        truncated=truncated,
    )


def _build_docx_preview(
    data: bytes,
    *,
    filename: str,
    source_format: str,
    download_url: str,
) -> SourcePreviewDataResponse:
    from docx import Document

    doc = Document(io.BytesIO(data))
    paragraphs = [p.text for p in doc.paragraphs if p.text.strip()]
    tables: list[list[list[str]]] = []
    for table in doc.tables:
        table_rows = [[cell.text.strip() for cell in row.cells] for row in table.rows]
        if any(any(cell for cell in r) for r in table_rows):
            tables.append(table_rows)

    truncated = len(paragraphs) > MAX_TEXT_LINES
    section = SourcePreviewSection(
        title=None,
        paragraphs=paragraphs[:MAX_TEXT_LINES],
        tables=tables[:20],
    )
    return SourcePreviewDataResponse(
        kind="document",
        filename=filename,
        source_format=source_format,
        download_url=download_url,
        sections=[section],
        truncated=truncated or len(tables) > 20,
    )


def _build_pptx_preview(
    data: bytes,
    *,
    filename: str,
    source_format: str,
    download_url: str,
) -> SourcePreviewDataResponse:
    from pptx import Presentation

    prs = Presentation(io.BytesIO(data))
    sections: list[SourcePreviewSection] = []
    for idx, slide in enumerate(prs.slides, start=1):
        if len(sections) >= MAX_DOC_SECTIONS:
            break
        paragraphs: list[str] = []
        tables: list[list[list[str]]] = []
        for shape in slide.shapes:
            if shape.has_text_frame:
                text_frame = getattr(shape, "text_frame", None)
                if text_frame is not None:
                    for p in text_frame.paragraphs:
                        text = p.text.strip()
                        if text:
                            paragraphs.append(text)
            if shape.has_table:
                table = getattr(shape, "table", None)
                if table is not None:
                    table_rows = [[cell.text.strip() for cell in row.cells] for row in table.rows]
                    if any(any(cell for cell in r) for r in table_rows):
                        tables.append(table_rows)
        sections.append(
            SourcePreviewSection(
                title=f"Слайд {idx}",
                paragraphs=paragraphs,
                tables=tables,
            )
        )
    return SourcePreviewDataResponse(
        kind="document",
        filename=filename,
        source_format=source_format,
        download_url=download_url,
        sections=sections,
        truncated=len(prs.slides) > MAX_DOC_SECTIONS,
    )


def build_source_preview_data(
    data: bytes,
    *,
    filename: str,
    source_format: str,
    mime_type: str,
    media_url: str,
    download_url: str,
    sheet: str | None = None,
    highlight_row: int | None = None,
) -> SourcePreviewDataResponse:
    """Формирует структурированный предпросмотр исходного файла напрямую из байтов S3."""
    fmt = source_format.upper()
    mime = mime_type.lower()

    if fmt in {"CSV", "TSV"} or mime in {"text/csv", "application/csv", "text/tab-separated-values"}:
        return _build_csv_preview(
            data,
            filename=filename,
            source_format=fmt or "CSV",
            download_url=download_url,
            highlight_row=highlight_row,
        )
    if fmt in {"XLSX", "XLS"} or "spreadsheet" in mime:
        return _build_xlsx_preview(
            data,
            filename=filename,
            source_format=fmt or "XLSX",
            download_url=download_url,
            sheet=sheet,
            highlight_row=highlight_row,
        )
    if fmt == "DOCX" or "wordprocessingml" in mime:
        return _build_docx_preview(
            data,
            filename=filename,
            source_format=fmt or "DOCX",
            download_url=download_url,
        )
    if fmt == "PPTX" or "presentationml" in mime:
        return _build_pptx_preview(
            data,
            filename=filename,
            source_format=fmt or "PPTX",
            download_url=download_url,
        )
    if fmt in TEXT_FORMATS or mime.startswith("text/") or mime in {"application/json", "application/xml"}:
        return _build_text_preview(
            data,
            filename=filename,
            source_format=fmt or "TXT",
            download_url=download_url,
        )
    if fmt in IMAGE_FORMATS or mime.startswith("image/"):
        return SourcePreviewDataResponse(
            kind="image",
            filename=filename,
            source_format=fmt or "IMAGE",
            download_url=download_url,
            media_url=media_url,
        )
    return SourcePreviewDataResponse(
        kind="pdf",
        filename=filename,
        source_format=fmt or "PDF",
        download_url=download_url,
        media_url=media_url,
    )
