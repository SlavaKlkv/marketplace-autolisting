"""Парсер изображений JPEG/PNG/TIFF/WEBP: метаданные и локатор без OCR."""

from __future__ import annotations

from app.parsers.limits import ParserResourceLimits, ensure_size_within_limit
from app.parsers.registry import ParsedBlock

_SIGNATURES: tuple[tuple[bytes, str], ...] = (
    (b"\xff\xd8\xff", "jpeg"),
    (b"\x89PNG\r\n\x1a\n", "png"),
    (b"II*\x00", "tiff"),
    (b"MM\x00*", "tiff"),
    (b"RIFF", "webp"),
)


class ImageParser:
    """Создаёт блок изображения с проверкой сигнатуры; OCR выполняется отдельным этапом."""

    supported_mime_types = (
        "image/jpeg",
        "image/png",
        "image/tiff",
        "image/webp",
    )

    def __init__(self, limits: ParserResourceLimits) -> None:
        self._limits = limits

    def parse(self, content: bytes, *, mime_type: str, source_name: str) -> list[ParsedBlock]:
        """Возвращает один media-блок на файл изображения."""
        ensure_size_within_limit(content, self._limits)
        kind = "unknown"
        for signature, name in _SIGNATURES:
            if content.startswith(signature):
                if name == "webp" and (len(content) < 12 or content[8:12] != b"WEBP"):
                    continue
                kind = name
                break
        return [
            ParsedBlock(
                block_family="media",
                block_type="image",
                source_locator=f"{source_name}:image:0",
                raw_content="",
                metadata={
                    "mime_type": mime_type,
                    "signature": kind,
                    "size_bytes": str(len(content)),
                    "extraction_route": "OCR_LAYOUT",
                },
            )
        ]
