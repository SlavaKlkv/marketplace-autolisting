"""Сборка ParserRegistry со всеми SourceParser MVP."""

from __future__ import annotations

from app.config import Settings, get_settings
from app.parsers.csv_parser import CsvParser
from app.parsers.docx_parser import DocxParser
from app.parsers.image import ImageParser
from app.parsers.limits import limits_from_settings
from app.parsers.pdf import PdfParser
from app.parsers.pptx_parser import PptxParser
from app.parsers.registry import ParserRegistry
from app.parsers.txt import TxtParser
from app.parsers.xlsx_parser import XlsxParser


def build_parser_registry(settings: Settings | None = None) -> ParserRegistry:
    """Регистрирует парсеры строго по проверенным MIME-типам."""
    resolved = settings or get_settings()
    limits = limits_from_settings(resolved)
    registry = ParserRegistry()
    parsers: list[object] = [
        PdfParser(limits),
        DocxParser(limits),
        PptxParser(limits),
        ImageParser(limits),
        TxtParser(limits),
        CsvParser(limits),
        XlsxParser(limits),
    ]
    for parser in parsers:
        registry.register(parser)  # type: ignore[arg-type]
    return registry
