"""Потоковый рендеринг страниц PDF в JPEG через PyMuPDF."""

from __future__ import annotations

from collections.abc import Iterator, Sequence
import logging

logger = logging.getLogger(__name__)


def iter_pdf_pages_jpeg(
    pdf_bytes: bytes,
    *,
    page_numbers: Sequence[int],
    dpi: int = 100,
    jpg_quality: int = 75,
) -> Iterator[tuple[int, bytes]]:
    """Потоково рендерит выбранные 1-based страницы PDF в JPEG через PyMuPDF без буферизации всего документа."""
    if not page_numbers:
        return
    import pymupdf

    document = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    try:
        for page_no in page_numbers:
            if page_no < 1 or page_no > document.page_count:
                continue
            try:
                page = document.load_page(page_no - 1)
                pixmap = page.get_pixmap(dpi=dpi)
                yield page_no, pixmap.tobytes("jpeg", jpg_quality=jpg_quality)
            except Exception as exc:  # noqa: BLE001
                logger.warning("Не удалось отрендерить страницу PDF %s: %s", page_no, exc)
    finally:
        document.close()


def render_pdf_pages_jpeg(
    pdf_bytes: bytes,
    *,
    page_numbers: Sequence[int],
    dpi: int = 100,
    jpg_quality: int = 75,
) -> dict[int, bytes]:
    """Рендерит выбранные 1-based страницы PDF в JPEG через PyMuPDF."""
    return dict(
        iter_pdf_pages_jpeg(
            pdf_bytes,
            page_numbers=page_numbers,
            dpi=dpi,
            jpg_quality=jpg_quality,
        )
    )
