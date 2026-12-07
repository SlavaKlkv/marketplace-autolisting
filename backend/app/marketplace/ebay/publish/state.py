from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.marketplace.base import SkuOutcome


@dataclass(slots=True)
class PublishState:
    """Изменяемое состояние публикации: нужно, чтобы классифицировать сбой по текущему этапу."""

    stage: str = "init"
    skus: list[str] = field(default_factory=list)
    offer_ids: dict[str, str] = field(default_factory=dict)
    group_key: str | None = None
    listing_id: str | None = None
    outcomes: list[SkuOutcome] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    fees: list[dict[str, Any]] = field(default_factory=list)
    image_urls: list[str] = field(default_factory=list)
