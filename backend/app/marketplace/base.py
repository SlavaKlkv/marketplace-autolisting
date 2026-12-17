"""Базовый контракт `MarketplaceAdapter` и общие модели публикации.

Контракт не зависит от конкретной площадки: адаптер принимает `ListingDraft` (согласованная версия
карточки + явно подтверждённая цена), проверяет готовность (`readiness`), публикует (`publish`) и умеет
восстановить состояние по внешним идентификаторам (`get_publication`). При отсутствии подключения адаптер
возвращает `CONNECTION_REQUIRED` и не подменяет публикацию экспортом.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from enum import StrEnum
import hashlib
import json
from typing import Any, Protocol, runtime_checkable

from pydantic import BaseModel, Field

from app.errors import AppError, ErrorCategory
from app.schemas.enums import PublicationStatus


@dataclass(frozen=True, slots=True)
class ImageBlob:
    """Бинарное изображение карточки для прямой загрузки в медиатеку площадки."""

    filename: str
    content: bytes
    mime_type: str


class MarketplaceErrorCode(StrEnum):
    """Канонические коды отказа публикации (попадают в `error_code` результата и в ответ API)."""

    CONNECTION_REQUIRED = "CONNECTION_REQUIRED"
    READINESS_FAILED = "READINESS_FAILED"
    FINGERPRINT_CONFLICT = "FINGERPRINT_CONFLICT"
    VERSION_CONFLICT = "VERSION_CONFLICT"
    MEDIA_REJECTED = "MEDIA_REJECTED"
    PUBLISH_UNCONFIRMED = "PUBLISH_UNCONFIRMED"
    READBACK_MISMATCH = "READBACK_MISMATCH"
    RATE_LIMITED = "RATE_LIMITED"
    TIMEOUT = "TIMEOUT"
    API_ERROR = "API_ERROR"


class ConnectionRequiredError(AppError):
    """Подключение к площадке не настроено (нет кредов / магазин недоступен)."""

    def __init__(self, message: str = "Подключение к магазину WooCommerce не настроено.") -> None:
        super().__init__(
            code=MarketplaceErrorCode.CONNECTION_REQUIRED.value,
            message=message,
            category=ErrorCategory.AUTH_CONFIG,
            http_status=409,
        )


class MarketplaceApiError(AppError):
    """Ответ площадки с ошибкой (HTTP-статус и разобранный список ошибок сохраняются для диагностики)."""

    def __init__(
        self,
        *,
        message: str,
        status_code: int,
        errors: list[dict[str, Any]] | None = None,
        retry_after: float | None = None,
    ) -> None:
        retryable = status_code >= 500 or status_code == 429
        super().__init__(
            code=MarketplaceErrorCode.RATE_LIMITED.value
            if status_code == 429
            else MarketplaceErrorCode.API_ERROR.value,
            message=message,
            category=(
                ErrorCategory.RATE_LIMIT
                if status_code == 429
                else ErrorCategory.PROVIDER_UNAVAILABLE
                if status_code >= 500
                else ErrorCategory.AUTH_CONFIG
                if status_code in (401, 403)
                else ErrorCategory.BUSINESS_VALIDATION
            ),
            http_status=502 if status_code >= 500 else 400,
            retryable=retryable,
        )
        self.status_code = status_code
        self.errors = errors or []
        self.retry_after = retry_after


class MarketplaceTimeoutError(AppError):
    """Таймаут/обрыв сети. `request_sent=True` — результат запроса на стороне площадки неизвестен."""

    def __init__(self, message: str, *, request_sent: bool) -> None:
        super().__init__(
            code=MarketplaceErrorCode.TIMEOUT.value,
            message=message,
            category=ErrorCategory.TIMEOUT,
            http_status=504,
            retryable=True,
        )
        self.request_sent = request_sent


class ListingDraft(BaseModel):
    """Согласованная версия карточки, готовая к проверке и публикации."""

    marketplace_id: str = "WOOCOMMERCE"
    sku: str
    title: str
    description: str = ""
    category_id: str | None = None
    categories: list[str] = Field(default_factory=list)
    brand: str | None = None
    mpn: str | None = None
    gtin: str | None = None
    aspects: dict[str, list[str]] = Field(default_factory=dict)
    attributes: dict[str, str] = Field(default_factory=dict)
    price: Decimal | None = None
    currency: str = "RUB"
    price_confirmed: bool = False
    quantity: int = 1
    image_urls: list[str] = Field(default_factory=list)
    card_version: int = 1
    approved_fingerprint: str | None = None


def _canonical_default(value: Any) -> Any:
    """Сериализует `Decimal` без хвостовых нулей, чтобы `10.0` и `10.00` давали один fingerprint."""
    if isinstance(value, Decimal):
        return format(value.normalize(), "f")
    raise TypeError(f"Неподдерживаемый тип для fingerprint: {type(value)!r}")


def compute_fingerprint(draft: ListingDraft) -> str:
    """Считает детерминированный SHA-256 содержимого карточки (без версии и самого fingerprint)."""
    payload = draft.model_dump(mode="python", exclude={"approved_fingerprint", "card_version"})
    raw = json.dumps(payload, default=_canonical_default, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


class IssueSeverity(StrEnum):
    """Серьёзность замечания: BLOCKING блокирует публикацию."""

    BLOCKING = "BLOCKING"
    WARNING = "WARNING"


class ReadinessIssue(BaseModel):
    """Одно замечание readiness-проверки.

    `code` — машинный идентификатор, `params` — параметры шаблона для локализации,
    `message` — человекочитаемый текст (по умолчанию на `ru`).
    """

    code: str
    severity: IssueSeverity = IssueSeverity.BLOCKING
    message: str
    field: str | None = None
    params: dict[str, Any] = Field(default_factory=dict)


class ReadinessReport(BaseModel):
    """Итог проверки готовности: `ready=True` только при отсутствии блокирующих замечаний."""

    ready: bool
    issues: list[ReadinessIssue] = Field(default_factory=list)
    computed_fingerprint: str | None = None
    checked_remote: bool = False

    @property
    def blocking(self) -> list[ReadinessIssue]:
        """Только блокирующие замечания."""
        return [issue for issue in self.issues if issue.severity is IssueSeverity.BLOCKING]

    @classmethod
    def from_issues(
        cls, issues: list[ReadinessIssue], *, fingerprint: str | None = None, checked_remote: bool = False
    ) -> ReadinessReport:
        """Собирает отчёт и вычисляет `ready` по блокирующим замечаниям."""
        ready = not any(issue.severity is IssueSeverity.BLOCKING for issue in issues)
        return cls(ready=ready, issues=issues, computed_fingerprint=fingerprint, checked_remote=checked_remote)


class PublishResult(BaseModel):
    """Результат `publish`. Подтверждённой считается только публикация с `confirmed_via_readback=True`."""

    status: PublicationStatus
    error_code: str | None = None
    message: str | None = None
    retryable: bool = False
    partial: bool = False
    marketplace_id: str = "WOOCOMMERCE"
    idempotency_key: str | None = None
    fingerprint: str | None = None
    inventory_item_skus: list[str] = Field(default_factory=list)
    listing_id: str | None = None
    listing_url: str | None = None
    admin_url: str | None = None
    image_urls: list[str] = Field(default_factory=list)
    issues: list[ReadinessIssue] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    confirmed_via_readback: bool = False

    def to_publication_fields(self, draft: ListingDraft) -> dict[str, Any]:
        """Поля для записи `MarketplacePublication` (без привязки к job/card)."""
        return {
            "adapter_key": "woocommerce",
            "marketplace_id": self.marketplace_id,
            "external_category_id": draft.category_id,
            "external_item_id": next(iter(self.inventory_item_skus), None) or draft.sku,
            "external_offer_id": None,
            "external_listing_id": self.listing_id,
            "idempotency_key": self.idempotency_key,
            "approved_fingerprint": self.fingerprint,
            "product_card_version": draft.card_version,
            "publication_status": self.status.value,
            "media_manifest": [{"position": i, "url": url} for i, url in enumerate(self.image_urls)],
            "error_details": (
                {"code": self.error_code, "message": self.message, "partial": self.partial} if self.error_code else {}
            ),
        }


class PublicationRef(BaseModel):
    """Внешние идентификаторы для read-back/восстановления после сбоя."""

    sku: str | None = None
    external_id: str | None = None
    marketplace_id: str = "WOOCOMMERCE"


class PublicationSnapshot(BaseModel):
    """Фактическое состояние публикации на стороне площадки."""

    found: bool
    status: PublicationStatus
    listing_id: str | None = None
    listing_url: str | None = None
    image_urls: list[str] = Field(default_factory=list)
    quantity: int | None = None
    checked_at: datetime | None = None


@runtime_checkable
class MarketplaceAdapter(Protocol):
    """Унифицированный интерфейс передачи карточек в целевую площадку."""

    marketplace_code: str

    def validate_listing(self, draft: ListingDraft, *, current_card_version: int | None = None) -> ReadinessReport:
        """Локальная проверка без сетевых вызовов."""
        ...

    def readiness(self, draft: ListingDraft, *, current_card_version: int | None = None) -> ReadinessReport:
        """Полная проверка готовности."""
        ...

    def publish(
        self,
        draft: ListingDraft,
        *,
        idempotency_key: str,
        current_card_version: int | None = None,
        images: list[ImageBlob] | None = None,
    ) -> PublishResult:
        """Публикует карточку; повтор с тем же `idempotency_key` безопасен."""
        ...

    def get_publication(self, ref: PublicationRef) -> PublicationSnapshot:
        """Читает фактическое состояние публикации (read-back)."""
        ...
