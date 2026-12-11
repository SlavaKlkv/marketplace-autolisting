"""Выбор картинок PPTX для VLM: растр слайда, а не архив презентации."""

from __future__ import annotations

import dataclasses
from io import BytesIO

from PIL import Image
from pptx import Presentation
from pptx.util import Inches

from app.parsers.limits import ParserResourceLimits
from app.parsers.pptx_parser import PptxParser
from app.services.job_pipeline.vlm_office import non_pdf_vlm_targets, raster_image_mime

PPTX_MIME = "application/vnd.openxmlformats-officedocument.presentationml.presentation"
LIMITS = ParserResourceLimits(max_file_size_bytes=10_000_000, max_pdf_pages=10)


def test_raster_image_mime_accepts_jpeg_png_webp_only() -> None:
    assert raster_image_mime(b"\xff\xd8\xff\xe0") == "image/jpeg"
    png = b"\x89PNG\r\n\x1a\nrest"
    assert raster_image_mime(png) == "image/png"
    assert raster_image_mime(b"RIFF" + b"\x00\x00\x00\x00" + b"WEBP") == "image/webp"
    assert raster_image_mime(b"\x01\x00\x00\x00emf") is None
    assert raster_image_mime(b"") is None


def _png_bytes() -> bytes:
    image = Image.new("RGB", (8, 8), "red")
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def _presentation(text: str) -> tuple[bytes, list[dict[str, object]]]:
    presentation = Presentation()
    slide = presentation.slides.add_slide(presentation.slide_layouts[6])
    if text:
        box = slide.shapes.add_textbox(Inches(0.3), Inches(0.2), Inches(8), Inches(1))
        box.text_frame.text = text
    slide.shapes.add_picture(BytesIO(_png_bytes()), Inches(1), Inches(1.5), Inches(2), Inches(2))
    output = BytesIO()
    presentation.save(output)
    content = output.getvalue()
    blocks = [
        dataclasses.asdict(block)
        for block in PptxParser(LIMITS).parse(content, mime_type=PPTX_MIME, source_name="supplier_presentation.pptx")
    ]
    return content, blocks


def test_pptx_picture_is_sent_as_png_when_slide_has_little_text() -> None:
    content, blocks = _presentation("Каталог")
    images = [block for block in blocks if block["block_type"] == "image"]
    targets = non_pdf_vlm_targets(
        content=content,
        mime_type=PPTX_MIME,
        blocks=blocks,
        image_blocks=images,
        filename="supplier_presentation.pptx",
        text_threshold=200,
    )
    assert len(targets) == 1
    _page, payload, mime, locator = targets[0]
    assert payload.startswith(b"\x89PNG")
    assert not payload.startswith(b"PK")
    assert mime == "image/png"
    assert locator.endswith(":picture=1") or ":picture=" in locator


def test_pptx_picture_is_skipped_when_slide_text_is_enough() -> None:
    content, blocks = _presentation("Описание товара " * 30)
    images = [block for block in blocks if block["block_type"] == "image"]
    targets = non_pdf_vlm_targets(
        content=content,
        mime_type=PPTX_MIME,
        blocks=blocks,
        image_blocks=images,
        filename="supplier_presentation.pptx",
        text_threshold=200,
    )
    assert targets == []


def test_office_archive_is_not_sent_as_a_single_image() -> None:
    assert (
        non_pdf_vlm_targets(
            content=b"PK\x03\x04",
            mime_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            blocks=[],
            image_blocks=[{"block_type": "image", "source_locator": "book.xlsx:image:0"}],
            filename="book.xlsx",
            text_threshold=200,
        )
        == []
    )


def test_standalone_image_keeps_original_bytes() -> None:
    jpeg = b"\xff\xd8\xff\xe0payload"
    targets = non_pdf_vlm_targets(
        content=jpeg,
        mime_type="image/jpeg",
        blocks=[],
        image_blocks=[{"source_locator": "chair.jpg:image:0"}],
        filename="chair.jpg",
        text_threshold=200,
    )
    assert targets == [(None, jpeg, "image/jpeg", "chair.jpg:image:0")]


def test_broken_pptx_and_non_picture_shapes_are_skipped() -> None:
    content, blocks = _presentation("Каталог")
    images = [block for block in blocks if block["block_type"] == "image"]
    text_shape = {
        "block_type": "image",
        "source_locator": "supplier_presentation.pptx:slide=1:picture=0",
        "raw_content": "",
    }
    out_of_range = {
        "block_type": "image",
        "source_locator": "supplier_presentation.pptx:slide=1:picture=9",
        "raw_content": "",
    }
    skipped = non_pdf_vlm_targets(
        content=content,
        mime_type=PPTX_MIME,
        blocks=blocks,
        image_blocks=[*images, text_shape, out_of_range, {"block_type": "image", "source_locator": "no-picture"}],
        filename="supplier_presentation.pptx",
        text_threshold=200,
    )
    assert len(skipped) == 1
    assert (
        non_pdf_vlm_targets(
            content=b"not-a-pptx",
            mime_type=PPTX_MIME,
            blocks=[],
            image_blocks=images,
            filename="supplier_presentation.pptx",
            text_threshold=200,
        )
        == []
    )
    missing_slide = {
        "block_type": "image",
        "source_locator": "supplier_presentation.pptx:slide=9:picture=0",
    }
    assert (
        non_pdf_vlm_targets(
            content=content,
            mime_type=PPTX_MIME,
            blocks=blocks,
            image_blocks=[missing_slide],
            filename="supplier_presentation.pptx",
            text_threshold=200,
        )
        == []
    )
