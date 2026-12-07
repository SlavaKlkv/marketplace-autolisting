"""Ordered media manifest, валидация HTTPS URL и клиент eBay Media API (EPS).

Проверки URL: только `https`, без userinfo, не localhost/приватные IP (eBay не достанет такой файл), без
дубликатов; для presigned S3-ссылок вычисляется срок действия и отбрасываются ссылки, которые истекут до того,
как eBay успеет их забрать. Доступность проверяется отдельно (`check_reachability`).
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
import ipaddress
from typing import Literal
from urllib.parse import parse_qs, urlsplit

import httpx
from pydantic import BaseModel

from app.marketplace.base import IssueSeverity, MarketplaceApiError, ReadinessIssue
from app.marketplace.ebay.http import EbayHttp
from app.marketplace.ebay.rate_limit import OperationReservation

MAX_MEDIA_ITEMS = 24
MediaRole = Literal["IMAGE", "VIDEO", "DOCUMENT"]

MEDIA_URL_INVALID = "MEDIA_URL_INVALID"
MEDIA_URL_EXPIRED = "MEDIA_URL_EXPIRED"
MEDIA_URL_EXPIRING = "MEDIA_URL_EXPIRING"
MEDIA_URL_UNREACHABLE = "MEDIA_URL_UNREACHABLE"
MEDIA_TOO_MANY = "MEDIA_TOO_MANY"
MEDIA_DUPLICATE = "MEDIA_DUPLICATE"
MEDIA_EMPTY = "IMAGES_MISSING"


class MediaManifestItem(BaseModel):
    """Элемент упорядоченного манифеста: позиция 0 — главное изображение."""

    position: int
    url: str
    role: MediaRole = "IMAGE"
    aspect_value: str | None = None


def build_manifest(urls: list[str]) -> list[MediaManifestItem]:
    """Строит манифест из упорядоченного списка URL (порядок сохраняется)."""
    return [MediaManifestItem(position=index, url=url) for index, url in enumerate(urls)]


def is_eps_url(url: str) -> bool:
    """URL уже размещён на EPS eBay (повторная загрузка через Media API не нужна)."""
    host = (urlsplit(url).hostname or "").lower()
    return host.endswith("ebayimg.com") or host.endswith(".sandbox.ebay.com")


def parse_presigned_expiry(url: str) -> datetime | None:
    """Момент истечения presigned-ссылки (SigV4 `X-Amz-Date`+`X-Amz-Expires` или SigV2 `Expires`)."""
    query = {key.lower(): values[0] for key, values in parse_qs(urlsplit(url).query).items() if values}
    try:
        if "x-amz-date" in query and "x-amz-expires" in query:
            started = datetime.strptime(query["x-amz-date"], "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC)
            return started + timedelta(seconds=int(query["x-amz-expires"]))
        if "expires" in query:
            return datetime.fromtimestamp(int(query["expires"]), tz=UTC)
    except ValueError, OverflowError, OSError:
        return None
    return None


def _is_private_host(host: str) -> bool:
    """Localhost, внутренние имена и приватные/loopback IP недоступны для загрузки eBay."""
    if host in {"localhost"} or host.endswith((".local", ".internal", ".localhost")):
        return True
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return "." not in host  # короткое имя без домена (например, имя docker-сервиса)
    return not address.is_global


def validate_manifest(
    items: list[MediaManifestItem], *, now: datetime | None = None, min_remaining_seconds: int = 900
) -> list[ReadinessIssue]:
    """Локальная валидация манифеста без сетевых вызовов."""
    moment = now or datetime.now(UTC)
    issues: list[ReadinessIssue] = []
    if not any(item.role == "IMAGE" for item in items):
        issues.append(ReadinessIssue(code=MEDIA_EMPTY, message="Нужно минимум одно изображение.", field="image_urls"))
    if len(items) > MAX_MEDIA_ITEMS:
        issues.append(
            ReadinessIssue(
                code=MEDIA_TOO_MANY, message=f"Не более {MAX_MEDIA_ITEMS} медиа-файлов в листинге.", field="image_urls"
            )
        )
    seen: set[str] = set()
    for item in items:
        field = f"image_urls[{item.position}]"
        parts = urlsplit(item.url)
        host = (parts.hostname or "").lower()
        if parts.scheme != "https" or not host or parts.username or parts.password:
            issues.append(
                ReadinessIssue(
                    code=MEDIA_URL_INVALID, message="Нужен публичный HTTPS URL без учётных данных.", field=field
                )
            )
            continue
        if _is_private_host(host):
            issues.append(
                ReadinessIssue(code=MEDIA_URL_INVALID, message=f"Хост {host!r} недоступен для eBay.", field=field)
            )
            continue
        if item.url in seen:
            issues.append(ReadinessIssue(code=MEDIA_DUPLICATE, message="Повторяющийся URL в манифесте.", field=field))
        seen.add(item.url)
        expiry = parse_presigned_expiry(item.url)
        if expiry is None:
            continue
        if expiry <= moment:
            issues.append(ReadinessIssue(code=MEDIA_URL_EXPIRED, message="Временная ссылка уже истекла.", field=field))
        elif expiry - moment < timedelta(seconds=min_remaining_seconds):
            issues.append(
                ReadinessIssue(
                    code=MEDIA_URL_EXPIRING,
                    message="Временная ссылка истекает слишком скоро: перевыпустите её перед публикацией.",
                    field=field,
                )
            )
    return issues


def check_reachability(
    client: httpx.Client, items: list[MediaManifestItem], *, timeout: float = 10.0
) -> list[ReadinessIssue]:
    """Проверяет, что каждый URL отдаёт 2xx и `image/*` (HEAD, затем Range-GET для серверов без HEAD)."""
    issues: list[ReadinessIssue] = []
    for item in items:
        if item.role != "IMAGE":
            continue
        field = f"image_urls[{item.position}]"
        try:
            response = client.head(item.url, timeout=timeout)
            if response.status_code in (403, 405, 501):
                response = client.get(item.url, headers={"Range": "bytes=0-0"}, timeout=timeout)
        except httpx.HTTPError:
            issues.append(
                ReadinessIssue(code=MEDIA_URL_UNREACHABLE, message="URL недоступен (сеть/таймаут).", field=field)
            )
            continue
        if response.status_code not in (200, 206):
            issues.append(
                ReadinessIssue(
                    code=MEDIA_URL_UNREACHABLE, message=f"URL вернул HTTP {response.status_code}.", field=field
                )
            )
            continue
        content_type = response.headers.get("Content-Type", "")
        if content_type and not content_type.lower().startswith("image/"):
            issues.append(
                ReadinessIssue(
                    code=MEDIA_URL_INVALID,
                    message=f"Ожидался image/*, получен {content_type!r}.",
                    field=field,
                    severity=IssueSeverity.BLOCKING,
                )
            )
    return issues


class EpsImage(BaseModel):
    """Изображение, загруженное в EPS eBay через Media API."""

    image_id: str
    eps_url: str
    expiration_date: str | None = None


class MediaApi:
    """Клиент eBay Media API (хост `apim.sandbox.ebay.com`, `v1_beta`)."""

    def __init__(self, http: EbayHttp) -> None:
        self._http = http

    def create_image_from_url(self, url: str, *, reservation: OperationReservation | None = None) -> EpsImage:
        """`createImageFromUrl` + чтение результата: возвращает EPS-URL, который затем идёт в `imageUrls`."""
        response = self._http.request(
            "POST",
            "/commerce/media/v1_beta/image/create_image_from_url",
            bucket="media",
            host="apim",
            json={"imageUrl": url},
            expected=(200, 201),
            reservation=reservation,
        )
        image_id = response.headers.get("Location", "").rstrip("/").rsplit("/", 1)[-1]
        if not image_id:
            body = response.json() if response.content else {}
            image_id = str(body.get("imageId", "")) if isinstance(body, dict) else ""
        if not image_id:
            raise MarketplaceApiError(message="Media API не вернул идентификатор изображения.", status_code=502)
        return self.get_image(image_id)

    def get_image(self, image_id: str) -> EpsImage:
        """`getImage`: EPS-URL и срок хранения."""
        payload = self._http.get_json(f"/commerce/media/v1_beta/image/{image_id}", bucket="media", host="apim")
        return EpsImage(
            image_id=image_id,
            eps_url=str(payload.get("imageUrl", "")),
            expiration_date=payload.get("expirationDate"),
        )
