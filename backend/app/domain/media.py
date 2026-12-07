"""Подготовка медиа: точная дедупликация, план производных и метаданные изображений."""

from dataclasses import dataclass, field
import hashlib
from io import BytesIO
from typing import Any

from PIL import Image, UnidentifiedImageError

# Размеры производных: (тип, максимальная сторона в пикселях)
DERIVATIVE_TARGETS: tuple[tuple[str, int], ...] = (("THUMBNAIL", 256), ("PREVIEW", 1024), ("MARKETPLACE", 2000))
MAX_IMAGE_PIXELS = 50_000_000


class ImageMetadataError(ValueError):
    """Файл не является корректным безопасным изображением."""


@dataclass(slots=True)
class DedupeResult:
    """Уникальные элементы и соответствие дубликатов оставленным."""

    unique: list[dict[str, Any]] = field(default_factory=list)
    duplicates: dict[str, str] = field(default_factory=dict)


def dedupe_exact(items: list[dict[str, Any]]) -> DedupeResult:
    """Убирает точные дубликаты по `content_sha256`, оставляя первый элемент; дубликаты не теряются."""
    result = DedupeResult()
    first_by_hash: dict[str, str] = {}
    for item in items:
        digest = str(item["content_sha256"]).lower()
        kept = first_by_hash.get(digest)
        if kept is None:
            first_by_hash[digest] = str(item["id"])
            result.unique.append(item)
        else:
            result.duplicates[str(item["id"])] = kept
    return result


def plan_derivatives(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Планирует производные без увеличения: целевая сторона не больше исходной."""
    plan: list[dict[str, Any]] = []
    for item in items:
        width, height = int(item["width"]), int(item["height"])
        longest = max(width, height)
        if longest <= 0:
            continue
        for kind, max_side in DERIVATIVE_TARGETS:
            if longest < max_side:
                continue
            scale = max_side / longest
            plan.append(
                {
                    "source_id": str(item["id"]),
                    "kind": kind,
                    "max_side": max_side,
                    "width": max(1, round(width * scale)),
                    "height": max(1, round(height * scale)),
                    "format": "WEBP" if kind == "THUMBNAIL" else "JPEG",
                }
            )
    return plan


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
