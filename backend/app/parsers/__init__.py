"""Реестр парсеров и унифицированное внутреннее представление источников."""

from app.parsers.factory import build_parser_registry
from app.parsers.ocr_router import (
    OcrIssueDraft,
    OcrPageOutcome,
    OcrRouter,
    build_ocr_cache_key,
)
from app.parsers.registry import ParsedBlock, ParserRegistry, SourceParser
from app.parsers.routing import choose_extraction_route

__all__ = [
    "ParsedBlock",
    "ParserRegistry",
    "SourceParser",
    "build_parser_registry",
    "choose_extraction_route",
    "OcrRouter",
    "OcrPageOutcome",
    "OcrIssueDraft",
    "build_ocr_cache_key",
]
