from __future__ import annotations

import httpx

from app.config import Settings
from app.marketplace.base import ListingDraft, ReadinessIssue
from app.marketplace.ebay.media import MediaApi, build_manifest, check_reachability, is_eps_url
from app.marketplace.ebay.publish.state import PublishState


def prepare_media(
    draft: ListingDraft,
    state: PublishState,
    *,
    client: httpx.Client,
    settings: Settings,
    media: MediaApi,
    upload_media: bool,
) -> tuple[ListingDraft, list[ReadinessIssue]]:
    """Проверяет доступность URL и (опционально) загружает файлы в EPS через Media API."""
    state.stage = "media"
    urls = list(dict.fromkeys([*draft.image_urls, *(u for v in draft.variants for u in v.image_urls)]))
    manifest = build_manifest(urls)
    issues = check_reachability(client, manifest, timeout=settings.ebay_http_timeout_seconds)
    if issues:
        return draft, issues
    mapping: dict[str, str] = {}
    if upload_media:
        for url in urls:
            mapping[url] = url if is_eps_url(url) else media.create_image_from_url(url).eps_url

    def convert(items: list[str]) -> list[str]:
        return [mapping.get(u, u) for u in items]

    payload_draft = draft.model_copy(
        update={
            "image_urls": convert(draft.image_urls),
            "variants": [v.model_copy(update={"image_urls": convert(v.image_urls)}) for v in draft.variants],
        }
    )
    state.image_urls = list(payload_draft.image_urls)
    return payload_draft, []
