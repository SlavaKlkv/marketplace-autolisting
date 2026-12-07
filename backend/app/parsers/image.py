"""Парсер изображений JPEG/PNG/TIFF/WEBP: метаданные и локатор без OCR."""

from __future__ import annotations

from io import BytesIO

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
    """Создаёт блок изображения с проверкой сигнатуры и валидацией через Pillow."""

    supported_mime_types = (
        "image/jpeg",
        "image/png",
        "image/tiff",
        "image/webp",
    )

    def __init__(self, limits: ParserResourceLimits) -> None:
        self._limits = limits

    def parse(self, content: bytes, *, mime_type: str, source_name: str) -> list[ParsedBlock]:
        """Возвращает media-блок или изолированный image_error при битом файле."""
        ensure_size_within_limit(content, self._limits)
        kind = _detect_signature(content)
        metadata: dict[str, str] = {
            "mime_type": mime_type,
            "signature": kind,
            "size_bytes": str(len(content)),
            "extraction_route": "OCR_LAYOUT",
        }

        try:
            from PIL import Image
        except ImportError:  # pragma: no cover
            return [
                ParsedBlock(
                    block_family="media",
                    block_type="image",
                    source_locator=f"{source_name}:image:0",
                    raw_content="",
                    metadata=metadata,
                )
            ]

        try:
            with Image.open(BytesIO(content)) as image:
                image.verify()
            with Image.open(BytesIO(content)) as image:
                width, height = image.size
                frames = 1
                if getattr(image, "n_frames", 1) > 1:
                    frames = int(image.n_frames)
                metadata.update(
                    {
                        "width": str(width),
                        "height": str(height),
                        "frames": str(frames),
                        "format": (image.format or kind).lower(),
                    }
                )
        except Exception as exc:  # noqa: BLE001
            return [
                ParsedBlock(
                    block_family="media",
                    block_type="image_error",
                    source_locator=f"{source_name}:image:0",
                    raw_content="",
                    metadata={
                        **metadata,
                        "error": str(exc)[:500],
                        "isolated": "true",
                    },
                )
            ]

        return [
            ParsedBlock(
                block_family="media",
                block_type="image",
                source_locator=f"{source_name}:image:0",
                raw_content="",
                metadata=metadata,
            )
        ]


def _detect_signature(content: bytes) -> str:
    """Определяет формат по magic bytes."""
    for signature, name in _SIGNATURES:
        if content.startswith(signature):
            if name == "webp" and (len(content) < 12 or content[8:12] != b"WEBP"):
                continue
            return name
    return "unknown"
