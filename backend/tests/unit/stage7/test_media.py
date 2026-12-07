"""Ordered media manifest, срок жизни presigned URL, доступность и Media API."""

from __future__ import annotations

from datetime import UTC, datetime

import httpx
import pytest
import respx

from app.marketplace.base import MarketplaceApiError
from app.marketplace.ebay.adapter import EbayMarketplaceAdapter
from app.marketplace.ebay.media import (
    MediaManifestItem,
    build_manifest,
    check_reachability,
    is_eps_url,
    parse_presigned_expiry,
    validate_manifest,
)
from tests.unit.stage7.conftest import NOW
from tests.unit.stage7.fake_ebay import EPS_BASE, FakeEbay


def codes(issues) -> list[str]:  # type: ignore[no-untyped-def]
    return [i.code for i in issues]


def test_manifest_preserves_order() -> None:
    manifest = build_manifest(["https://a.example.com/1.jpg", "https://a.example.com/2.jpg"])
    assert [(m.position, m.url) for m in manifest] == [
        (0, "https://a.example.com/1.jpg"),
        (1, "https://a.example.com/2.jpg"),
    ]
    assert all(m.role == "IMAGE" for m in manifest)


def test_validate_manifest_rejects_bad_urls() -> None:
    urls = [
        "http://a.example.com/1.jpg",
        "https://user:pw@a.example.com/2.jpg",
        "https://localhost/3.jpg",
        "https://10.0.0.5/4.jpg",
        "https://minio/5.jpg",
        "https://a.local/6.jpg",
        "https:///no-host.jpg",
        "https://a.example.com/ok.jpg",
    ]
    issues = validate_manifest(build_manifest(urls), now=NOW)
    assert codes(issues) == ["MEDIA_URL_INVALID"] * 7
    assert [i.field for i in issues] == [f"image_urls[{n}]" for n in range(7)]


def test_validate_manifest_empty_and_video_only() -> None:
    assert codes(validate_manifest([], now=NOW)) == ["IMAGES_MISSING"]
    video = [MediaManifestItem(position=0, url="https://a.example.com/v.mp4", role="VIDEO")]
    assert codes(validate_manifest(video, now=NOW)) == ["IMAGES_MISSING"]


def test_presigned_expiry_parsing() -> None:
    sigv4 = "https://b.example.com/x.jpg?X-Amz-Date=20261207T110000Z&X-Amz-Expires=3600"
    assert parse_presigned_expiry(sigv4) == datetime(2026, 12, 7, 12, 0, tzinfo=UTC)
    sigv2 = "https://b.example.com/x.jpg?Expires=1796644800"
    assert parse_presigned_expiry(sigv2) == datetime.fromtimestamp(1796644800, tz=UTC)
    assert parse_presigned_expiry("https://b.example.com/x.jpg") is None
    assert parse_presigned_expiry("https://b.example.com/x.jpg?X-Amz-Date=bad&X-Amz-Expires=1") is None
    assert parse_presigned_expiry("https://b.example.com/x.jpg?Expires=abc") is None


def test_expired_and_expiring_urls() -> None:
    expired = "https://b.example.com/a.jpg?X-Amz-Date=20261207T100000Z&X-Amz-Expires=60"
    expiring = "https://b.example.com/b.jpg?X-Amz-Date=20261207T115500Z&X-Amz-Expires=600"
    fresh = "https://b.example.com/c.jpg?X-Amz-Date=20261207T115900Z&X-Amz-Expires=3600"
    issues = validate_manifest(build_manifest([expired, expiring, fresh]), now=NOW, min_remaining_seconds=900)
    assert codes(issues) == ["MEDIA_URL_EXPIRED", "MEDIA_URL_EXPIRING"]


def test_is_eps_url() -> None:
    assert is_eps_url(f"{EPS_BASE}/x.jpg")
    assert is_eps_url("https://i.ebayimg.com/images/g/x/s-l1600.jpg")
    assert not is_eps_url("https://cdn.example.com/x.jpg")


def test_reachability_statuses(router: respx.MockRouter) -> None:
    router.head("https://c.example.com/ok.jpg").respond(200, headers={"Content-Type": "image/jpeg"})
    router.head("https://c.example.com/gone.jpg").respond(404)
    router.head("https://c.example.com/html.jpg").respond(200, headers={"Content-Type": "text/html"})
    router.head("https://c.example.com/nohead.jpg").respond(405)
    router.get("https://c.example.com/nohead.jpg").respond(206, headers={"Content-Type": "image/png"})
    router.head("https://c.example.com/slow.jpg").mock(side_effect=httpx.ReadTimeout("slow"))
    items = build_manifest([f"https://c.example.com/{name}.jpg" for name in ("ok", "gone", "html", "nohead", "slow")])
    items.append(MediaManifestItem(position=5, url="https://c.example.com/doc.pdf", role="DOCUMENT"))
    with httpx.Client() as client:
        issues = check_reachability(client, items)

    assert [(i.code, i.field) for i in issues] == [
        ("MEDIA_URL_UNREACHABLE", "image_urls[1]"),
        ("MEDIA_URL_INVALID", "image_urls[2]"),
        ("MEDIA_URL_UNREACHABLE", "image_urls[4]"),
    ]


def test_media_api_create_image_from_url(adapter: EbayMarketplaceAdapter, fake: FakeEbay) -> None:
    image = adapter.media.create_image_from_url("https://cdn.example.com/img/1.jpg")

    assert image.image_id == "IMG1"
    assert image.eps_url == f"{EPS_BASE}/IMG1.jpg"
    assert image.expiration_date == "2027-12-07T00:00:00Z"
    assert fake.images["src:IMG1"] == "https://cdn.example.com/img/1.jpg"
    assert "/commerce/media/v1_beta/image/create_image_from_url" in fake.paths("POST")


def test_media_api_missing_image_id(adapter: EbayMarketplaceAdapter, fake: FakeEbay) -> None:
    import httpx as _httpx

    fake.overrides.append(("GET", r"/commerce/media/.*", _httpx.Response(200, json={"imageUrl": "x"})))
    fake.overrides.append(
        ("POST", r"/commerce/media/v1_beta/image/create_image_from_url", _httpx.Response(201, json={}))
    )
    with pytest.raises(MarketplaceApiError):
        adapter.media.create_image_from_url("https://cdn.example.com/img/1.jpg")
