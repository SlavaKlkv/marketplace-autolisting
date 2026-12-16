"""Детерминированный предпросмотр исходных файлов из S3 без использования ИИ."""

from __future__ import annotations

import csv
import io
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

MAX_TABLE_ROWS = 200
MAX_TEXT_LINES = 400
MAX_DOC_SECTIONS = 100
MAX_DOC_IMAGES = 30

TABLE_FORMATS: frozenset[str] = frozenset({"CSV", "TSV", "XLSX", "XLS"})
TEXT_FORMATS: frozenset[str] = frozenset({"TXT", "MD", "JSON", "XML"})
DOCUMENT_FORMATS: frozenset[str] = frozenset({"DOCX", "PPTX"})
IMAGE_FORMATS: frozenset[str] = frozenset({"JPEG", "JPG", "PNG", "WEBP", "TIFF", "GIF"})


class SourcePreviewTableRow(BaseModel):
    row_number: int
    cells: list[str]


class SourcePreviewBlock(BaseModel):
    kind: Literal["paragraph", "image"] = "paragraph"
    text: str = ""
    image_index: int | None = None


class SourcePreviewSection(BaseModel):
    title: str | None = None
    paragraphs: list[str] = Field(default_factory=list)
    tables: list[list[list[str]]] = Field(default_factory=list)
    # Порядок документа: абзацы и картинки вперемешку.
    blocks: list[SourcePreviewBlock] = Field(default_factory=list)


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
    # URL картинки по индексу (`SourcePreviewBlock.image_index`) для документа целиком.
    images: list[str] = Field(default_factory=list)
    truncated: bool = False


def _decode_text_bytes(data: bytes) -> str:
    """Декодирует текстовый файл с приоритетом UTF-8 и безопасным fallback."""
    for encoding in ("utf-8-sig", "utf-8", "cp1251", "latin-1"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


IMAGE_CONTENT_TYPES: dict[str, str] = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".bmp": "image/bmp",
    ".tif": "image/tiff",
    ".tiff": "image/tiff",
    ".emf": "image/x-emf",
    ".wmf": "image/x-wmf",
    ".webp": "image/webp",
}


def image_content_type(blob: bytes, filename: str = "") -> str | None:
    """Возвращает MIME-тип изображения по сигнатуре байтов или расширению имени."""
    if blob.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if blob.startswith(b"\xff\xd8"):
        return "image/jpeg"
    if blob.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif"
    if blob.startswith(b"BM"):
        return "image/bmp"
    if blob.startswith((b"II*\x00", b"MM\x00*")):
        return "image/tiff"
    if blob[:4] == b"RIFF" and blob[8:12] == b"WEBP":
        return "image/webp"
    suffix = Path(filename).suffix.lower()
    if suffix == ".emf" and blob[:4] == b"\x01\x00\x00\x00":
        return "image/x-emf"
    return IMAGE_CONTENT_TYPES.get(suffix)


def _docx_image_ids(element: object) -> list[str]:
    """rId изображений в порядке следования по дереву XML (body/абзац/ячейка/таблица)."""
    from docx.oxml.ns import qn

    ids: list[str] = []
    for blip in element.findall(".//" + qn("a:blip")):  # type: ignore[attr-defined]
        rid = blip.get(qn("r:embed"))
        if rid:
            ids.append(rid)
    imagedata_tag = "{urn:schemas-microsoft-com:vml}imagedata"
    for imagedata in element.findall(".//" + imagedata_tag):  # type: ignore[attr-defined]
        rid = imagedata.get(qn("r:id"))
        if rid:
            ids.append(rid)
    return ids


def _docx_image_blob(doc: object, rid: str) -> bytes | None:
    """Байты изображения DOCX по идентификатору связи (`rId`); None, если это не картинка."""
    rel = doc.part.rels.get(rid)  # type: ignore[attr-defined]
    if rel is None or rel.is_external:
        return None
    part = rel.target_part
    blob = bytes(part.blob)
    mime = (part.content_type or "").lower()
    if not mime.startswith("image/") or mime.endswith("+xml"):
        mime = image_content_type(blob, str(part.partname)) or ""
    if not mime.startswith("image/"):
        return None
    return blob


def _pptx_shape_image_blob(shape: object) -> bytes | None:
    """Байты картинки фигуры PPTX; None для не-картинок."""
    image = getattr(shape, "image", None)
    if image is None:
        return None
    try:
        blob = bytes(image.blob)
    except Exception:
        return None
    return blob or None


def extract_document_image(doc: object, index: int) -> tuple[bytes, str] | None:
    """Байты и MIME-тип изображения по его порядковому номеру (DOCX/XLSX/PPTX)."""
    from docx.document import Document as DocxDocument

    if isinstance(doc, DocxDocument):
        ids = _docx_image_ids(doc.element.body)
        if index < 0 or index >= len(ids):
            return None
        blob = _docx_image_blob(doc, ids[index])
        if blob is None:
            return None
        return blob, image_content_type(blob) or "image/png"

    try:
        import openpyxl
    except ImportError:  # pragma: no cover - openpyxl входит в зависимости
        openpyxl = None
    if openpyxl is not None and isinstance(doc, openpyxl.Workbook):
        seen = 0
        for sheet in doc.worksheets:
            for image in getattr(sheet, "_images", []):
                try:
                    blob = bytes(image._data())
                except Exception:
                    continue
                if not blob:
                    continue
                if seen == index:
                    fmt = str(getattr(image, "format", "") or "").lower()
                    mime = image_content_type(blob, "x." + fmt) or "image/png"
                    return blob, mime
                seen += 1
        return None

    from pptx.presentation import Presentation

    if isinstance(doc, Presentation):
        seen = 0
        for slide in doc.slides:
            for shape in slide.shapes:
                blob = _pptx_shape_image_blob(shape)
                if blob is None:
                    continue
                if seen == index:
                    return blob, image_content_type(blob) or "image/png"
                seen += 1
        return None

    return None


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
    images_base_url: str,
) -> SourcePreviewDataResponse:
    from docx import Document
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    doc = Document(io.BytesIO(data))
    blocks: list[SourcePreviewBlock] = []
    image_index = 0
    paragraphs_count = 0

    def append_image() -> None:
        nonlocal image_index
        if image_index >= MAX_DOC_IMAGES:
            return
        blocks.append(SourcePreviewBlock(kind="image", image_index=image_index))
        image_index += 1

    def append_paragraph(text: str) -> None:
        nonlocal paragraphs_count
        text = text.strip()
        if not text or paragraphs_count >= MAX_TEXT_LINES:
            return
        paragraphs_count += 1
        blocks.append(SourcePreviewBlock(kind="paragraph", text=text))

    for item in doc.iter_inner_content():
        if isinstance(item, Paragraph):
            for rid in _docx_image_ids(item._p):
                if _docx_image_blob(doc, rid) is not None:
                    append_image()
            append_paragraph(item.text)
            continue
        if not isinstance(item, Table):
            continue
        rows = list(item.rows)
        if not rows:
            continue
        table_has_images = bool(_docx_image_ids(item._tbl))
        table_has_text = any(cell.text.strip() for row in rows for cell in row.cells)
        if not table_has_images and not table_has_text:
            continue
        for row in rows:
            cells = list(row.cells)
            row_texts = [cell.text.strip() for cell in cells if cell.text.strip()]
            row_image_ids = [rid for cell in cells for rid in _docx_image_ids(cell._tc)]
            if row_texts:
                append_paragraph(" | ".join(row_texts))
            for rid in row_image_ids:
                if _docx_image_blob(doc, rid) is not None:
                    append_image()

    section = SourcePreviewSection(
        title=None,
        paragraphs=[block.text for block in blocks if block.kind == "paragraph"],
        tables=[],
        blocks=blocks,
    )
    return SourcePreviewDataResponse(
        kind="document",
        filename=filename,
        source_format=source_format,
        download_url=download_url,
        sections=[section],
        images=[f"{images_base_url}/images/{idx}" for idx in range(image_index)],
        truncated=paragraphs_count >= MAX_TEXT_LINES,
    )


def _build_pptx_preview(
    data: bytes,
    *,
    filename: str,
    source_format: str,
    download_url: str,
    images_base_url: str,
) -> SourcePreviewDataResponse:
    from pptx import Presentation

    prs = Presentation(io.BytesIO(data))
    sections: list[SourcePreviewSection] = []
    image_index = 0

    for idx, slide in enumerate(prs.slides, start=1):
        if len(sections) >= MAX_DOC_SECTIONS:
            break
        blocks: list[SourcePreviewBlock] = []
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
                            blocks.append(SourcePreviewBlock(kind="paragraph", text=text))
            if shape.has_table:
                table = getattr(shape, "table", None)
                if table is not None:
                    table_rows = [[cell.text.strip() for cell in row.cells] for row in table.rows]
                    if any(any(cell for cell in r) for r in table_rows):
                        tables.append(table_rows)
                        for row in table_rows:
                            row_text = " | ".join(cell for cell in row if cell)
                            if row_text:
                                blocks.append(SourcePreviewBlock(kind="paragraph", text=row_text))
            if _pptx_shape_image_blob(shape) is not None and image_index < MAX_DOC_IMAGES:
                blocks.append(SourcePreviewBlock(kind="image", image_index=image_index))
                image_index += 1
        sections.append(
            SourcePreviewSection(
                title=f"Слайд {idx}",
                paragraphs=paragraphs,
                tables=tables,
                blocks=blocks,
            )
        )
    return SourcePreviewDataResponse(
        kind="document",
        filename=filename,
        source_format=source_format,
        download_url=download_url,
        sections=sections,
        images=[f"{images_base_url}/images/{idx}" for idx in range(image_index)],
        truncated=len(prs.slides) > MAX_DOC_SECTIONS or image_index >= MAX_DOC_IMAGES,
    )


def build_source_preview_data(
    data: bytes,
    *,
    filename: str,
    source_format: str,
    mime_type: str,
    media_url: str,
    download_url: str,
    images_base_url: str | None = None,
    sheet: str | None = None,
    highlight_row: int | None = None,
) -> SourcePreviewDataResponse:
    """Формирует структурированный предпросмотр исходного файла напрямую из байтов S3."""
    fmt = source_format.upper()
    mime = mime_type.lower()
    images_base = (images_base_url or media_url).rstrip("/")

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
            images_base_url=images_base,
        )
    if fmt == "PPTX" or "presentationml" in mime:
        return _build_pptx_preview(
            data,
            filename=filename,
            source_format=fmt or "PPTX",
            download_url=download_url,
            images_base_url=images_base,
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

