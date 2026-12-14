"""Allowlist форматов на этапе сессии загрузки и filename-aware sniff."""

from __future__ import annotations

import pytest

from app.errors import AppError
from app.services.mime_sniff import sniff_format
from app.services.source_formats import format_from_filename, resolve_upload_mime


def test_format_from_filename_aliases() -> None:
    assert format_from_filename("a.JPG") == "JPEG"
    assert format_from_filename("scan.tif") == "TIFF"
    assert format_from_filename("price.XLSX") == "XLSX"
    assert format_from_filename("unsupported-sample.svg") is None


def test_resolve_upload_mime_fills_empty_declared() -> None:
    fmt, mime = resolve_upload_mime(filename="notes.txt", declared_mime=None)
    assert fmt == "TXT"
    assert mime == "text/plain"
    fmt, mime = resolve_upload_mime(filename="list.csv", declared_mime="application/octet-stream")
    assert fmt == "CSV"
    assert mime == "text/csv"


def test_resolve_upload_mime_rejects_unsupported_and_mismatch() -> None:
    with pytest.raises(AppError) as unsupported:
        resolve_upload_mime(filename="unsupported-sample.json", declared_mime="application/json")
    assert unsupported.value.code == "UNSUPPORTED_FORMAT"

    with pytest.raises(AppError) as mismatch:
        resolve_upload_mime(filename="a.pdf", declared_mime="image/png")
    assert mismatch.value.code == "UNSUPPORTED_FORMAT"


def test_sniff_uses_filename_for_text_and_office_without_mime() -> None:
    assert sniff_format(b"hello", None, filename="notes.txt") == ("TXT", "text/plain")
    assert sniff_format(b"a,b\n1,2\n", None, filename="prices.csv") == ("CSV", "text/csv")

    zip_header = b"PK\x03\x04" + b"\0" * 20
    assert sniff_format(zip_header, None, filename="book.xlsx")[0] == "XLSX"
    assert sniff_format(zip_header, None, filename="deck.pptx")[0] == "PPTX"
    assert sniff_format(zip_header, None, filename="doc.docx")[0] == "DOCX"
