"""Этап 3.3: fixtures DOCX/PPTX/TIFF/WEBP через ParserRegistry."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.parsers.docx_parser import DocxParser
from app.parsers.factory import build_parser_registry
from app.parsers.image import ImageParser
from app.parsers.limits import ParserResourceLimits
from app.parsers.pptx_parser import PptxParser

DOCS = Path(__file__).resolve().parents[1] / "fixtures" / "documents"


def _limits() -> ParserResourceLimits:
    return ParserResourceLimits(max_file_size_bytes=5 * 1024 * 1024, max_pdf_pages=20)


def test_docx_preserves_body_order_with_table() -> None:
    """DOCX сохраняет порядок: heading → paragraph → table → paragraph."""
    content = (DOCS / "office" / "sample.docx").read_bytes()
    blocks = DocxParser(_limits()).parse(
        content,
        mime_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        source_name="sample.docx",
    )
    types = [b.block_type for b in blocks]
    assert "heading" in types
    assert types.index("heading") < types.index("paragraph")
    first_table = next(i for i, b in enumerate(blocks) if b.block_type in {"header_cell", "cell"})
    assert first_table > types.index("paragraph")
    assert any(b.raw_content == "D-1" for b in blocks)
    assert any(b.block_type == "header_cell" and b.raw_content == "SKU" for b in blocks)


def test_pptx_table_and_picture() -> None:
    """PPTX извлекает текст, таблицу и picture block."""
    content = (DOCS / "office" / "sample.pptx").read_bytes()
    blocks = PptxParser(_limits()).parse(
        content,
        mime_type="application/vnd.openxmlformats-officedocument.presentationml.presentation",
        source_name="sample.pptx",
    )
    assert any(b.raw_content == "PPTX Catalog" for b in blocks)
    assert any(b.block_type == "header_cell" and b.raw_content == "SKU" for b in blocks)
    picture = next(b for b in blocks if b.block_type == "image")
    assert picture.metadata.get("width_emu")


def test_webp_and_multiframe_tiff() -> None:
    """WEBP и multi-frame TIFF валидируются Pillow с width/height/frames."""
    limits = _limits()
    webp = ImageParser(limits).parse(
        (DOCS / "images" / "sample.webp").read_bytes(),
        mime_type="image/webp",
        source_name="sample.webp",
    )
    assert webp[0].block_type == "image"
    assert webp[0].metadata["signature"] == "webp"
    assert int(webp[0].metadata["width"]) > 0

    tiff = ImageParser(limits).parse(
        (DOCS / "images" / "sample.tiff").read_bytes(),
        mime_type="image/tiff",
        source_name="sample.tiff",
    )
    assert tiff[0].block_type == "image"
    assert tiff[0].metadata["signature"] == "tiff"
    assert int(tiff[0].metadata["frames"]) >= 2


def test_corrupt_tiff_is_isolated_error() -> None:
    """Битый TIFF даёт image_error с isolated=true и не падает целиком."""
    blocks = ImageParser(_limits()).parse(
        (DOCS / "images" / "corrupt.tiff").read_bytes(),
        mime_type="image/tiff",
        source_name="corrupt.tiff",
    )
    assert len(blocks) == 1
    assert blocks[0].block_type == "image_error"
    assert blocks[0].metadata["isolated"] == "true"


@pytest.mark.parametrize(
    ("relative", "mime"),
    [
        ("tables/catalog_multisheet.xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
        ("tables/catalog_only.csv", "text/csv"),
        ("office/sample.docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
        ("office/sample.pptx", "application/vnd.openxmlformats-officedocument.presentationml.presentation"),
        ("images/sample.webp", "image/webp"),
        ("images/sample.tiff", "image/tiff"),
    ],
)
def test_registry_parses_stage33_fixtures(relative: str, mime: str) -> None:
    """Все fixtures Этапа 3.3 проходят через ParserRegistry без исключений."""
    registry = build_parser_registry()
    content = (DOCS / relative).read_bytes()
    blocks = registry.resolve(mime).parse(content, mime_type=mime, source_name=Path(relative).name)
    assert blocks
