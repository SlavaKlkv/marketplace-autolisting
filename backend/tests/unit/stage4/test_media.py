"""Тесты подготовки медиа."""

import hashlib
from io import BytesIO

from PIL import Image
import pytest

from app.domain import media
from app.domain.media import ImageMetadataError, dedupe_exact, extract_image_metadata, plan_derivatives


def _png(width: int = 4, height: int = 3, mode: str = "RGB", fmt: str = "PNG") -> bytes:
    buffer = BytesIO()
    Image.new(mode, (width, height)).save(buffer, format=fmt)
    return buffer.getvalue()


def test_dedupe_exact_keeps_first_and_tracks_duplicates() -> None:
    items = [
        {"id": "1", "content_sha256": "AA"},
        {"id": "2", "content_sha256": "bb"},
        {"id": "3", "content_sha256": "aa"},
        {"id": "4", "content_sha256": "aa"},
    ]
    result = dedupe_exact(items)
    assert [i["id"] for i in result.unique] == ["1", "2"]
    assert result.duplicates == {"3": "1", "4": "1"}


def test_plan_derivatives_never_upscales() -> None:
    plan = plan_derivatives(
        [
            {"id": "big", "width": 4000, "height": 2000},
            {"id": "small", "width": 300, "height": 100},
            {"id": "tiny", "width": 10, "height": 10},
            {"id": "zero", "width": 0, "height": 0},
        ]
    )
    big = [p for p in plan if p["source_id"] == "big"]
    assert [p["kind"] for p in big] == ["THUMBNAIL", "PREVIEW", "MARKETPLACE"]
    assert big[0]["width"] == 256 and big[0]["height"] == 128 and big[0]["format"] == "WEBP"
    assert big[1]["format"] == "JPEG"
    assert [p["kind"] for p in plan if p["source_id"] == "small"] == ["THUMBNAIL"]
    assert {p["source_id"] for p in plan} == {"big", "small"}


def test_plan_derivatives_minimum_one_pixel() -> None:
    plan = plan_derivatives([{"id": "wide", "width": 5000, "height": 1}])
    assert all(p["height"] == 1 for p in plan)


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
