"""Модели ответов сервиса публикации карточек в WooCommerce."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field

from app.marketplace.base import ReadinessIssue
from app.schemas.enums import PublicationStatus


class CardPublicationResult(BaseModel):
    """Итог публикации или актуальный статус карточки в магазине WooCommerce."""

    card_id: UUID
    title: str | None = None
    status: PublicationStatus
    confirmed_via_readback: bool = False
    listing_id: str | None = None
    listing_url: str | None = None
    admin_url: str | None = None
    sku: str | None = None
    marketplace_id: str = "WOOCOMMERCE"
    error_code: str | None = None
    error_message: str | None = None
    issues: list[ReadinessIssue] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    updated_at: datetime | None = None


class BulkCardPublishResult(BaseModel):
    """Сводка массовой публикации карточек в WooCommerce."""

    total: int
    published: int
    unconfirmed: int
    failed: int
    results: list[CardPublicationResult] = Field(default_factory=list)
