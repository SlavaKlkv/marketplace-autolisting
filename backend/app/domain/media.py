"""Подготовка медиа: метаданные изображений."""

import hashlib
from io import BytesIO
from typing import Any

from PIL import Image, UnidentifiedImageError

MAX_IMAGE_PIXELS = 50_000_000


class ImageMetadataError(ValueError):
    """Файл не является корректным безопасным изображением."""


def extract_image_metadata(content: bytes) -> dict[str, Any]:
    """Читает размеры/формат через Pillow с защитой от decompression bomb."""
    try:
        with Image.open(BytesIO(content)) as image:
            width, height = image.size
            if width * height > MAX_IMAGE_PIXELS:
                raise ImageMetadataError("Изображение превышает лимит пикселей")
            image.verify()
            fmt, mode = image.format, image.mode
    except ImageMetadataError:
        raise
    except (
        UnidentifiedImageError,
        OSError,
        SyntaxError,
        Image.DecompressionBombError,
        Image.DecompressionBombWarning,
    ) as exc:
        raise ImageMetadataError(f"Не удалось прочитать изображение: {exc}") from exc
    return {
        "width": width,
        "height": height,
        "format": fmt,
        "mode": mode,
        "has_alpha": mode in {"RGBA", "LA", "PA"} or mode.endswith("A"),
        "size_bytes": len(content),
        "content_sha256": hashlib.sha256(content).hexdigest(),
    }
