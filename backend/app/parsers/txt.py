"""Детерминированный парсер TXT (UTF-8)."""

from __future__ import annotations

from app.parsers.limits import ParserResourceLimits, ensure_size_within_limit
from app.parsers.registry import ParsedBlock


class TxtParser:
    """Извлекает текст TXT с локатором диапазона символов."""

    supported_mime_types = ("text/plain",)

    def __init__(self, limits: ParserResourceLimits) -> None:
        self._limits = limits

    def parse(self, content: bytes, *, mime_type: str, source_name: str) -> list[ParsedBlock]:
        """Возвращает один текстовый блок на весь файл."""
        ensure_size_within_limit(content, self._limits)
        text = content.decode("utf-8")
        return [
            ParsedBlock(
                block_family="text",
                block_type="document",
                source_locator=f"{source_name}:chars:0-{len(text)}",
                raw_content=text,
                metadata={"mime_type": mime_type, "encoding": "utf-8"},
            )
        ]
