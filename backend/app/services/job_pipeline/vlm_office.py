"""Цели VLM для отдельных файлов-картинок и встроенных рисунков PPTX."""

from __future__ import annotations

from io import BytesIO
import re
from typing import Any

from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE
from pptx.shapes.picture import Picture

from app.services.job_pipeline.vlm_batch import VlmTarget

_SLIDE_RE = re.compile(r":slide=(\d+)(?::|$)")
_PICTURE_RE = re.compile(r":slide=(\d+):picture=(\d+)$")


def raster_image_mime(data: bytes) -> str | None:
    """Возвращает MIME JPEG/PNG/WebP либо None для EMF, WMF и прочих форматов."""
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if len(data) >= 12 and data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def non_pdf_vlm_targets(
    *,
    content: bytes,
    mime_type: str,
    blocks: list[dict[str, Any]],
    image_blocks: list[dict[str, Any]],
    filename: str,
    text_threshold: int,
) -> list[VlmTarget]:
    """Собирает картинки для VLM. Архив PPTX, DOCX или XLSX целиком не отправляется."""
    mime = mime_type.strip().lower()
    if "presentationml" in mime:
        return _pptx_picture_targets(content, blocks, image_blocks, text_threshold)
    if "wordprocessingml" in mime or "spreadsheetml" in mime:
        return []
    image_mime = mime if mime.startswith("image/") else "image/jpeg"
    locator = (
        str(image_blocks[0].get("source_locator") or f"{filename}:image:0") if image_blocks else f"{filename}:image:0"
    )
    return [(None, content, image_mime, locator)]


def _slide_text_lengths(blocks: list[dict[str, Any]]) -> dict[int, int]:
    """Суммарная длина уже извлечённого текста по номеру слайда."""
    lengths: dict[int, int] = {}
    for block in blocks:
        if block.get("block_type") == "image":
            continue
        match = _SLIDE_RE.search(str(block.get("source_locator") or ""))
        if match is None:
            continue
        slide_no = int(match.group(1))
        lengths[slide_no] = lengths.get(slide_no, 0) + len(str(block.get("raw_content") or "").strip())
    return lengths


def _pptx_picture_targets(
    content: bytes,
    blocks: list[dict[str, Any]],
    image_blocks: list[dict[str, Any]],
    text_threshold: int,
) -> list[VlmTarget]:
    """Берёт байты рисунков слайда. Пропускает слайд с достаточным текстом и нерастровые файлы."""
    try:
        presentation = Presentation(BytesIO(content))
    except Exception:  # noqa: BLE001
        return []
    text_lengths = _slide_text_lengths(blocks)
    targets: list[VlmTarget] = []
    for block in image_blocks:
        locator = str(block.get("source_locator") or "")
        match = _PICTURE_RE.search(locator)
        if match is None:
            continue
        slide_no = int(match.group(1))
        shape_index = int(match.group(2))
        if text_lengths.get(slide_no, 0) >= text_threshold:
            continue
        if slide_no < 1 or slide_no > len(presentation.slides):
            continue
        slide = presentation.slides[slide_no - 1]
        if shape_index >= len(slide.shapes):
            continue
        shape = slide.shapes[shape_index]
        if shape.shape_type != MSO_SHAPE_TYPE.PICTURE or not isinstance(shape, Picture):
            continue
        try:
            blob = bytes(shape.image.blob)
        except Exception:  # noqa: BLE001
            continue
        image_mime = raster_image_mime(blob)
        if image_mime is None:
            continue
        targets.append((None, blob, image_mime, locator))
    return targets
