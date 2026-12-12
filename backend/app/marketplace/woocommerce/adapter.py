"""Реализация `MarketplaceAdapter` для локального магазина WooCommerce."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

import httpx

from app.config import Settings
from app.marketplace.base import (
    ConnectionRequiredError,
    ImageBlob,
    ListingDraft,
    MarketplaceApiError,
    MarketplaceErrorCode,
    MarketplaceTimeoutError,
    PublicationRef,
    PublicationSnapshot,
    PublishResult,
    ReadinessIssue,
    ReadinessReport,
    compute_fingerprint,
)
from app.marketplace.readiness import check_readiness
from app.marketplace.woocommerce.client import WooCommerceClient, WooCommerceCredentials
from app.schemas.enums import PublicationStatus


def build_woocommerce_adapter(settings: Settings) -> WooCommerceAdapter:
    """Фабрика адаптера WooCommerce для FastAPI DI."""
    return WooCommerceAdapter(settings)


def _normalize_price(raw: Any) -> Decimal | None:
    if raw is None or str(raw).strip() == "":
        return None
    try:
        return Decimal(str(raw)).quantize(Decimal("0.01"))
    except InvalidOperation, ValueError:
        return None


class WooCommerceAdapter:
    """Адаптер публикации и read-back сверки для WooCommerce REST API."""

    marketplace_code = "woocommerce"

    def __init__(
        self,
        settings: Settings,
        *,
        http_client: httpx.Client | None = None,
        credentials: WooCommerceCredentials | None = None,
    ) -> None:
        self.settings = settings
        self.marketplace_id = "WOOCOMMERCE"
        self.store_currency = settings.woocommerce_currency.upper()
        self.public_url = settings.woocommerce_public_url.rstrip("/")
        self.client = WooCommerceClient(settings, http_client=http_client, credentials=credentials)

    @property
    def is_connected(self) -> bool:
        """Есть ли базовая конфигурация и креды для подключения к WooCommerce."""
        return self.client.has_credentials

    def close(self) -> None:
        """Освобождает ресурсы HTTP-клиента."""
        self.client.close()

    def admin_product_url(self, product_id: str | int | None) -> str | None:
        """Ссылка на редактирование товара в админке WordPress."""
        if not product_id or not self.public_url:
            return None
        return f"{self.public_url}/wp-admin/post.php?post={product_id}&action=edit"

    def connection_status(self) -> dict[str, Any]:
        """Возвращает статус подключения (без секретов) с живым пингом `system_status`."""
        has_creds = self.is_connected
        live_connected = False
        if has_creds:
            try:
                self.client.system_status(timeout=3.0)
                live_connected = True
            except ConnectionRequiredError, MarketplaceApiError, MarketplaceTimeoutError:
                live_connected = False
        return {
            "provider": "woocommerce",
            "store_url": self.public_url,
            "admin_url": f"{self.public_url}/wp-admin/" if self.public_url else "",
            "currency": self.store_currency,
            "credentials": has_creds,
            "connected": live_connected,
        }

    def validate_listing(self, draft: ListingDraft, *, current_card_version: int | None = None) -> ReadinessReport:
        """Локальная проверка черновика без сетевых вызовов."""
        return check_readiness(
            draft,
            current_card_version=current_card_version,
            store_currency=self.store_currency,
            adapter_key="woocommerce",
        )

    def readiness(self, draft: ListingDraft, *, current_card_version: int | None = None) -> ReadinessReport:
        """Полная проверка готовности к публикации в WooCommerce."""
        extra: list[ReadinessIssue] = []
        if not self.is_connected:
            extra.append(
                ReadinessIssue(
                    code=MarketplaceErrorCode.CONNECTION_REQUIRED.value,
                    message=(
                        "Креды WooCommerce не настроены "
                        "(запустите make dev или задайте WOOCOMMERCE_USERNAME/WOOCOMMERCE_APP_PASSWORD)."
                    ),
                )
            )
        return check_readiness(
            draft,
            current_card_version=current_card_version,
            store_currency=self.store_currency,
            adapter_key="woocommerce",
            extra_issues=extra,
        )

    def _build_product_payload(
        self,
        draft: ListingDraft,
        *,
        idempotency_key: str,
        fingerprint: str,
        uploaded_image_ids: list[int],
    ) -> dict[str, Any]:
        attributes: list[dict[str, Any]] = []
        if draft.brand:
            attributes.append({"name": "Бренд", "options": [draft.brand], "visible": True})
        for key, value in draft.attributes.items():
            if value.strip():
                attributes.append({"name": key, "options": [value.strip()], "visible": True})

        short_desc = draft.description.strip().splitlines()[0][:250] if draft.description.strip() else ""
        payload: dict[str, Any] = {
            "name": draft.title.strip(),
            "type": "simple",
            "status": "publish",
            "sku": draft.sku,
            "regular_price": str(draft.price.quantize(Decimal("0.01"))) if draft.price is not None else "",
            "description": draft.description,
            "short_description": short_desc,
            "manage_stock": True,
            "stock_quantity": max(0, draft.quantity),
            "images": [{"id": media_id} for media_id in uploaded_image_ids],
            "attributes": attributes,
            "meta_data": [
                {"key": "_autolisting_card_version", "value": str(draft.card_version)},
                {"key": "_autolisting_fingerprint", "value": fingerprint},
                {"key": "_autolisting_idempotency_key", "value": idempotency_key},
            ],
        }
        return payload

    def publish(
        self,
        draft: ListingDraft,
        *,
        idempotency_key: str,
        current_card_version: int | None = None,
        images: list[ImageBlob] | None = None,
    ) -> PublishResult:
        """Публикует (или обновляет по SKU) товар в WooCommerce и подтверждает через read-back."""
        fingerprint = compute_fingerprint(draft)
        base: dict[str, Any] = {
            "marketplace_id": self.marketplace_id,
            "idempotency_key": idempotency_key,
            "fingerprint": fingerprint,
            "inventory_item_skus": [draft.sku],
        }
        if not self.is_connected:
            return PublishResult(
                status=PublicationStatus.FAILED,
                error_code=MarketplaceErrorCode.CONNECTION_REQUIRED.value,
                message="Подключение к магазину WooCommerce не настроено.",
                **base,
            )

        report = self.readiness(draft, current_card_version=current_card_version)
        if report.blocking:
            return PublishResult(
                status=PublicationStatus.FAILED,
                error_code=MarketplaceErrorCode.READINESS_FAILED.value,
                message=report.blocking[0].message,
                issues=report.issues,
                **base,
            )

        uploaded_ids: list[int] = []
        uploaded_urls: list[str] = []
        for blob in images or []:
            try:
                media_id, source_url = self.client.upload_media(blob.filename, blob.content, blob.mime_type)
            except MarketplaceApiError as exc:
                return PublishResult(
                    status=PublicationStatus.FAILED,
                    error_code=MarketplaceErrorCode.MEDIA_REJECTED.value,
                    message=exc.message,
                    **base,
                )
            except MarketplaceTimeoutError as exc:
                return PublishResult(
                    status=PublicationStatus.FAILED,
                    error_code=MarketplaceErrorCode.TIMEOUT.value,
                    message=exc.message,
                    retryable=True,
                    **base,
                )
            uploaded_ids.append(media_id)
            if source_url:
                uploaded_urls.append(source_url)

        payload = self._build_product_payload(
            draft,
            idempotency_key=idempotency_key,
            fingerprint=fingerprint,
            uploaded_image_ids=uploaded_ids,
        )

        try:
            existing = self.client.find_product_by_sku(draft.sku)
            if existing is not None and existing.get("id") is not None:
                product = self.client.update_product(int(existing["id"]), payload)
            else:
                product = self.client.create_product(payload)
        except MarketplaceTimeoutError as exc:
            return PublishResult(
                status=PublicationStatus.UNCONFIRMED,
                error_code=MarketplaceErrorCode.PUBLISH_UNCONFIRMED.value,
                message=exc.message,
                retryable=True,
                image_urls=uploaded_urls,
                **base,
            )
        except MarketplaceApiError as exc:
            return PublishResult(
                status=PublicationStatus.FAILED,
                error_code=MarketplaceErrorCode.API_ERROR.value,
                message=exc.message,
                retryable=exc.retryable,
                image_urls=uploaded_urls,
                **base,
            )

        product_id = product.get("id")
        if product_id is None:
            return PublishResult(
                status=PublicationStatus.UNCONFIRMED,
                error_code=MarketplaceErrorCode.PUBLISH_UNCONFIRMED.value,
                message="WooCommerce не вернул ID товара.",
                retryable=True,
                **base,
            )

        # Read-back сверка фактического состояния товара в WooCommerce
        try:
            readback = self.client.get_product(int(product_id))
        except (MarketplaceTimeoutError, MarketplaceApiError) as exc:
            return PublishResult(
                status=PublicationStatus.UNCONFIRMED,
                error_code=MarketplaceErrorCode.PUBLISH_UNCONFIRMED.value,
                message=f"Товар создан (ID {product_id}), но read-back не удался: {exc}",
                retryable=True,
                listing_id=str(product_id),
                listing_url=str(product.get("permalink")) if product.get("permalink") else None,
                admin_url=self.admin_product_url(product_id),
                image_urls=uploaded_urls,
                **base,
            )

        if readback is None:
            return PublishResult(
                status=PublicationStatus.UNCONFIRMED,
                error_code=MarketplaceErrorCode.READBACK_MISMATCH.value,
                message="Товар не найден при контрольном чтении из WooCommerce.",
                listing_id=str(product_id),
                admin_url=self.admin_product_url(product_id),
                image_urls=uploaded_urls,
                **base,
            )

        rb_sku = str(readback.get("sku") or "")
        rb_status = str(readback.get("status") or "")
        rb_price = _normalize_price(readback.get("regular_price") or readback.get("price"))
        expected_price = draft.price.quantize(Decimal("0.01")) if draft.price is not None else None
        raw_images = readback.get("images")
        rb_images: list[Any] = raw_images if isinstance(raw_images, list) else []
        rb_image_urls = [str(img.get("src")) for img in rb_images if isinstance(img, dict) and img.get("src")]
        listing_url = str(readback.get("permalink") or product.get("permalink") or "") or None

        matched = (
            rb_sku == draft.sku
            and rb_status == "publish"
            and rb_price == expected_price
            and len(rb_images) >= len(uploaded_ids)
        )
        if not matched:
            return PublishResult(
                status=PublicationStatus.UNCONFIRMED,
                error_code=MarketplaceErrorCode.READBACK_MISMATCH.value,
                message="Данные товара при read-back отличаются от отправленных.",
                listing_id=str(product_id),
                listing_url=listing_url,
                admin_url=self.admin_product_url(product_id),
                image_urls=rb_image_urls or uploaded_urls,
                confirmed_via_readback=False,
                **base,
            )

        return PublishResult(
            status=PublicationStatus.PUBLISHED,
            listing_id=str(product_id),
            listing_url=listing_url,
            admin_url=self.admin_product_url(product_id),
            image_urls=rb_image_urls or uploaded_urls,
            confirmed_via_readback=True,
            **base,
        )

    def get_publication(self, ref: PublicationRef) -> PublicationSnapshot:
        """Читает фактическое состояние товара в WooCommerce по ID или SKU."""
        if not self.is_connected:
            raise ConnectionRequiredError()
        product: dict[str, Any] | None = None
        if ref.external_id and str(ref.external_id).isdigit():
            product = self.client.get_product(int(ref.external_id))
        if product is None and ref.sku:
            product = self.client.find_product_by_sku(ref.sku)
        if product is None:
            return PublicationSnapshot(
                found=False,
                status=PublicationStatus.NOT_SUBMITTED,
                checked_at=datetime.now(UTC),
            )
        raw_status = str(product.get("status") or "")
        status = PublicationStatus.PUBLISHED if raw_status == "publish" else PublicationStatus.SUBMITTED
        raw_images = product.get("images")
        images: list[Any] = raw_images if isinstance(raw_images, list) else []
        image_urls = [str(img.get("src")) for img in images if isinstance(img, dict) and img.get("src")]
        qty = product.get("stock_quantity")
        return PublicationSnapshot(
            found=True,
            status=status,
            listing_id=str(product["id"]) if product.get("id") is not None else None,
            listing_url=str(product["permalink"]) if product.get("permalink") else None,
            image_urls=image_urls,
            quantity=int(qty) if isinstance(qty, int) else None,
            checked_at=datetime.now(UTC),
        )
