"""Базовый контракт `MarketplaceAdapter` (раздел 5.10 ТЗ) и общие модели публикации.

Контракт не зависит от конкретной площадки: адаптер принимает `ListingDraft` (согласованная версия
карточки + явно подтверждённая цена), проверяет готовность (`readiness`), публикует (`publish`) и умеет
восстановить состояние по внешним идентификаторам (`get_publication`). При отсутствии подключения адаптер
возвращает `CONNECTION_REQUIRED` и не подменяет публикацию экспортом.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from enum import StrEnum
import hashlib
import json
from typing import Any, Protocol, runtime_checkable

from pydantic import BaseModel, Field

from app.errors import AppError, ErrorCategory
from app.schemas.enums import PublicationStatus

# ---------------------------------------------------------------------------
# Коды ошибок и исключения
# ---------------------------------------------------------------------------


class MarketplaceErrorCode(StrEnum):
    """Канонические коды отказа публикации (попадают в `error_code` результата и в ответ API)."""

    CONNECTION_REQUIRED = "CONNECTION_REQUIRED"
    READINESS_FAILED = "READINESS_FAILED"
    FINGERPRINT_CONFLICT = "FINGERPRINT_CONFLICT"
    VERSION_CONFLICT = "VERSION_CONFLICT"
    MEDIA_REJECTED = "MEDIA_REJECTED"
    PARTIAL_SUCCESS = "PARTIAL_SUCCESS"
    PUBLISH_UNCONFIRMED = "PUBLISH_UNCONFIRMED"
    READBACK_MISMATCH = "READBACK_MISMATCH"
    RATE_LIMITED = "RATE_LIMITED"
    TIMEOUT = "TIMEOUT"
    API_ERROR = "API_ERROR"
    PRODUCTION_HOST_BLOCKED = "PRODUCTION_HOST_BLOCKED"


class ConnectionRequiredError(AppError):
    """Подключение к площадке не настроено (нет ключей / user authorization)."""

    def __init__(
        self, message: str = "Подключение к eBay не настроено: задайте Sandbox-ключи и refresh token."
    ) -> None:
        super().__init__(
            code=MarketplaceErrorCode.CONNECTION_REQUIRED.value,
            message=message,
            category=ErrorCategory.AUTH_CONFIG,
            http_status=409,
        )


class ProductionHostBlockedError(AppError):
    """Попытка использовать production-хост/ключи eBay: в MVP разрешён только Sandbox."""

    def __init__(self, message: str = "Production-хост eBay заблокирован: разрешён только Sandbox.") -> None:
        super().__init__(
            code=MarketplaceErrorCode.PRODUCTION_HOST_BLOCKED.value,
            message=message,
            category=ErrorCategory.AUTH_CONFIG,
            http_status=403,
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


class RateLimitExceededError(AppError):
    """Локальный лимитер не смог выдать резерв за отведённое время."""

    def __init__(self, message: str, *, retry_after: float | None = None) -> None:
        super().__init__(
            code=MarketplaceErrorCode.RATE_LIMITED.value,
            message=message,
            category=ErrorCategory.RATE_LIMIT,
            http_status=429,
            retryable=True,
        )
        self.retry_after = retry_after


# ---------------------------------------------------------------------------
# Модели черновика листинга
# ---------------------------------------------------------------------------


class ListingPolicies(BaseModel):
    """Идентификаторы Business Policies продавца."""

    fulfillment_policy_id: str | None = None
    payment_policy_id: str | None = None
    return_policy_id: str | None = None


class ListingVariant(BaseModel):
    """Вариант (отдельный SKU) внутри вариативного листинга."""

    sku: str
    aspects: dict[str, list[str]] = Field(default_factory=dict)
    price: Decimal | None = None
    price_confirmed: bool = False
    quantity: int = 0
    image_urls: list[str] = Field(default_factory=list)
    gtin: str | None = None
    mpn: str | None = None


class ListingDraft(BaseModel):
    """Согласованная версия карточки, готовая к проверке и публикации.

    Для вариативного листинга `sku` — ключ группы (`inventoryItemGroupKey`), а `variants` — отдельные SKU.
    Цена продажи и количество — только явно подтверждённые пользователем значения.
    """

    marketplace_id: str = "EBAY_US"
    sku: str
    title: str
    description: str = ""
    category_id: str | None = None
    condition: str | None = None
    brand: str | None = None
    mpn: str | None = None
    gtin: str | None = None
    epid: str | None = None
    epid_confirmed: bool = False
    aspects: dict[str, list[str]] = Field(default_factory=dict)
    price: Decimal | None = None
    currency: str = "USD"
    price_confirmed: bool = False
    quantity: int = 0
    image_urls: list[str] = Field(default_factory=list)
    variants: list[ListingVariant] = Field(default_factory=list)
    varies_by: list[str] = Field(default_factory=list)
    aspects_image_varies_by: list[str] = Field(default_factory=list)
    policies: ListingPolicies = Field(default_factory=ListingPolicies)
    merchant_location_key: str | None = None
    content_language: str = "en-US"
    card_version: int = 1
    approved_fingerprint: str | None = None

    @property
    def is_variation(self) -> bool:
        """Листинг вариативный, если заданы варианты."""
        return bool(self.variants)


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


# ---------------------------------------------------------------------------
# Readiness и результат публикации
# ---------------------------------------------------------------------------


class IssueSeverity(StrEnum):
    """Серьёзность замечания: BLOCKING блокирует публикацию."""

    BLOCKING = "BLOCKING"
    WARNING = "WARNING"


class ReadinessIssue(BaseModel):
    """Одно замечание readiness-проверки."""

    code: str
    severity: IssueSeverity = IssueSeverity.BLOCKING
    message: str
    field: str | None = None


class ReadinessReport(BaseModel):
    """Итог `eBay Listing Readiness`: `ready=True` только при отсутствии блокирующих замечаний."""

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


class SkuOutcome(BaseModel):
    """Результат шага публикации для отдельного SKU (нужен для `partial success`)."""

    sku: str
    step: str
    ok: bool
    offer_id: str | None = None
    error_code: str | None = None
    message: str | None = None


class PublishResult(BaseModel):
    """Результат `publish`. Подтверждённой считается только публикация с `confirmed_via_readback=True`."""

    status: PublicationStatus
    error_code: str | None = None
    message: str | None = None
    retryable: bool = False
    partial: bool = False
    marketplace_id: str = "EBAY_US"
    idempotency_key: str | None = None
    fingerprint: str | None = None
    inventory_item_skus: list[str] = Field(default_factory=list)
    inventory_item_group_key: str | None = None
    offer_ids: dict[str, str] = Field(default_factory=dict)
    listing_id: str | None = None
    image_urls: list[str] = Field(default_factory=list)
    sku_results: list[SkuOutcome] = Field(default_factory=list)
    issues: list[ReadinessIssue] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    listing_fees: list[dict[str, Any]] = Field(default_factory=list)
    confirmed_via_readback: bool = False

    def to_publication_fields(self, draft: ListingDraft) -> dict[str, Any]:
        """Поля для записи `MarketplacePublication` (без привязки к job/card, их задаёт вызывающий код)."""
        first_offer = next(iter(self.offer_ids.values()), None)
        return {
            "adapter_key": "ebay",
            "marketplace_id": self.marketplace_id,
            "external_category_id": draft.category_id,
            "external_item_id": self.inventory_item_group_key or next(iter(self.inventory_item_skus), None),
            "external_offer_id": first_offer,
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
    """Внешние идентификаторы для read-back/восстановления после потери worker."""

    sku: str | None = None
    offer_id: str | None = None
    inventory_item_group_key: str | None = None
    marketplace_id: str = "EBAY_US"


class PublicationSnapshot(BaseModel):
    """Фактическое состояние публикации на стороне площадки."""

    found: bool
    status: PublicationStatus
    listing_id: str | None = None
    offers: list[dict[str, Any]] = Field(default_factory=list)
    image_urls: list[str] = Field(default_factory=list)
    quantity: int | None = None
    checked_at: datetime | None = None


# ---------------------------------------------------------------------------
# Контракт
# ---------------------------------------------------------------------------


@runtime_checkable
class MarketplaceAdapter(Protocol):
    """Унифицированный интерфейс передачи карточек в целевой маркетплейс."""

    marketplace_code: str

    def validate_listing(self, draft: ListingDraft, *, current_card_version: int | None = None) -> ReadinessReport:
        """Локальная проверка без сетевых вызовов (цена, версия/fingerprint, медиа-URL, структура)."""
        ...

    def readiness(self, draft: ListingDraft, *, current_card_version: int | None = None) -> ReadinessReport:
        """Полная проверка готовности: локальная + данные площадки (aspects, policies, locations)."""
        ...

    def publish(
        self, draft: ListingDraft, *, idempotency_key: str, current_card_version: int | None = None
    ) -> PublishResult:
        """Публикует карточку; повтор с тем же `idempotency_key` безопасен."""
        ...

    def get_publication(self, ref: PublicationRef) -> PublicationSnapshot:
        """Читает фактическое состояние публикации (read-back / реконсиляция `UNCONFIRMED`)."""
        ...
