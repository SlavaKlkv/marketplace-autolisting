"""Тесты подготовки медиа."""

import hashlib
from io import BytesIO

from PIL import Image
import pytest

from app.domain import media
from app.domain.media import ImageMetadataError, extract_image_metadata


def _png(width: int = 4, height: int = 3, mode: str = "RGB", fmt: str = "PNG") -> bytes:
    buffer = BytesIO()
    Image.new(mode, (width, height)).save(buffer, format=fmt)
    return buffer.getvalue()


def test_extract_metadata() -> None:
    data = _png(5, 7)
    meta = extract_image_metadata(data)
    assert meta["width"] == 5 and meta["height"] == 7 and meta["format"] == "PNG"
    assert meta["content_sha256"] == hashlib.sha256(data).hexdigest()
    assert meta["size_bytes"] == len(data) and meta["has_alpha"] is False
    assert extract_image_metadata(_png(2, 2, "RGBA"))["has_alpha"] is True


def test_extract_metadata_invalid_inputs() -> None:
    with pytest.raises(ImageMetadataError):
        extract_image_metadata(b"not an image")
    with pytest.raises(ImageMetadataError):
        extract_image_metadata(_png()[:30])


def test_extract_metadata_pixel_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(media, "MAX_IMAGE_PIXELS", 4)
    with pytest.raises(ImageMetadataError, match="лимит"):
        extract_image_metadata(_png(10, 10))
