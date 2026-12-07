"""Sell Feed API (LMS feed types) и Listing GraphQL API: заглушки с зафиксированными ограничениями Sandbox.

- Seller Hub feed upload в Sandbox недоступен: загрузка файла LMS-фида через Seller Hub не эмулируется.
- Listing GraphQL API — отдельный eBay-native lifecycle листинга; он намеренно не смешивается с Inventory API
  и в этом этапе представлен только описанием возможностей (без исполняемых мутаций).
"""

from __future__ import annotations

from typing import Any

from app.errors import AppError, ErrorCategory
from app.marketplace.ebay.http import EbayHttp

# Поддерживаемые Sell Feed API LMS-типы (task/result модель). Список расширяем по документации eBay.
LMS_FEED_TYPES: frozenset[str] = frozenset({"LMS_ACTIVE_INVENTORY_REPORT", "LMS_ORDER_REPORT", "LMS_ORDER_ACK"})

SELLER_HUB_UPLOAD_AVAILABLE_IN_SANDBOX = False
SELLER_HUB_UPLOAD_NOTE = "Seller Hub feed upload недоступен в eBay Sandbox: используйте Inventory API."

GRAPHQL_LIFECYCLE_NOTE = (
    "Listing GraphQL API — отдельный lifecycle листингов eBay; не смешивается с Inventory API "
    "(Offer/InventoryItem). Реализация отложена: в Sandbox доступность ограничена."
)


class SandboxFeatureUnavailableError(AppError):
    """Функция eBay недоступна в Sandbox."""

    def __init__(self, message: str = SELLER_HUB_UPLOAD_NOTE) -> None:
        super().__init__(
            code="SANDBOX_FEATURE_UNAVAILABLE",
            message=message,
            category=ErrorCategory.PROVIDER_UNAVAILABLE,
            http_status=501,
        )


class FeedApi:
    """Минимальный клиент Sell Feed API: создание task и чтение статуса."""

    def __init__(self, http: EbayHttp) -> None:
        self._http = http

    @staticmethod
    def supported_feed_types() -> list[str]:
        """Поддерживаемые LMS feed types."""
        return sorted(LMS_FEED_TYPES)

    def create_task(self, feed_type: str, *, schema_version: str = "1.0") -> str:
        """`createTask`: возвращает `taskId` из заголовка `Location`."""
        if feed_type not in LMS_FEED_TYPES:
            raise AppError(
                code="FEED_TYPE_UNSUPPORTED",
                message=f"Feed type {feed_type!r} не поддерживается.",
                category=ErrorCategory.BUSINESS_VALIDATION,
            )
        response = self._http.request(
            "POST",
            "/sell/feed/v1/task",
            bucket="feed",
            json={"feedType": feed_type, "schemaVersion": schema_version},
            expected=(200, 201, 202),
        )
        return response.headers.get("Location", "").rstrip("/").rsplit("/", 1)[-1]

    def get_task(self, task_id: str) -> dict[str, Any]:
        """`getTask`: статус и ссылки на результат."""
        return self._http.get_json(f"/sell/feed/v1/task/{task_id}", bucket="feed")

    @staticmethod
    def upload_via_seller_hub(_payload: bytes) -> None:
        """Seller Hub upload: всегда недоступен в Sandbox."""
        raise SandboxFeatureUnavailableError()


def graphql_capabilities() -> dict[str, Any]:
    """Описание Listing GraphQL API как отдельного lifecycle (без исполнения запросов)."""
    return {"implemented": False, "separate_lifecycle": True, "note": GRAPHQL_LIFECYCLE_NOTE}
