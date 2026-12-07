"""`EbayMarketplaceAdapter`: публикация карточек в eBay Sandbox поверх общего контракта `MarketplaceAdapter`.

Принципы:
- только Sandbox (`*.sandbox.ebay.com`); при `ebay_env != sandbox` адаптер не создаётся;
- без ключей/refresh token — `CONNECTION_REQUIRED`, без подмены публикации экспортом;
- публикация подтверждается только read-back (listingId, GET inventory item/group, GET offer, сверка `imageUrls`);
- таймаут после отправки `publishOffer` даёт `UNCONFIRMED` (не `FAILED`): повтор с тем же `idempotency_key`
  найдёт существующие offers и доведёт/подтвердит публикацию (восстановление после потери worker);
- `partial success` по SKU фиксируется в `sku_results`, группа не публикуется.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
import threading
from typing import Any

import httpx

from app.config import Settings
from app.marketplace.base import (
    ConnectionRequiredError,
    ListingDraft,
    MarketplaceErrorCode,
    PublicationRef,
    PublicationSnapshot,
    PublishResult,
    ReadinessIssue,
    ReadinessReport,
)
from app.marketplace.ebay.apis import AccountApi, MetadataApi, PolicySet, TaxonomyApi
from app.marketplace.ebay.auth import CachedToken, EbayTokenProvider, assert_sandbox_environment
from app.marketplace.ebay.catalog import CatalogApi, CatalogCandidate, CatalogSearchResult, apply_confirmed_epid
from app.marketplace.ebay.feed import FeedApi
from app.marketplace.ebay.http import EbayHttp
from app.marketplace.ebay.inventory import InventoryApi, OfferReadback
from app.marketplace.ebay.media import MediaApi
from app.marketplace.ebay.publish import PublishOrchestrator
from app.marketplace.ebay.rate_limit import DEFAULT_BUCKET, EbayRateLimiter, RateLimitRule
from app.marketplace.ebay.readiness import ReadinessContext, check_readiness
from app.schemas.enums import PublicationStatus

_shared_lock = threading.Lock()
_shared_limiter: EbayRateLimiter | None = None
_shared_tokens: dict[str, CachedToken] = {}


def limiter_from_settings(settings: Settings) -> EbayRateLimiter:
    """Лимитер с правилами из настроек (секундный burst и суточная квота)."""
    return EbayRateLimiter(
        {
            DEFAULT_BUCKET: (
                RateLimitRule(settings.ebay_rate_limit_per_second, 1.0),
                RateLimitRule(settings.ebay_rate_limit_per_day, 86400.0),
            )
        }
    )


def reset_shared_state() -> None:
    """Сбрасывает общий лимитер и кеш токенов (для тестов)."""
    global _shared_limiter
    with _shared_lock:
        _shared_limiter = None
        _shared_tokens.clear()


def build_ebay_adapter(settings: Settings) -> EbayMarketplaceAdapter:
    """Создаёт адаптер с процесс-общими лимитером и кешем токенов (между HTTP-запросами)."""
    global _shared_limiter
    assert_sandbox_environment(settings)
    with _shared_lock:
        if _shared_limiter is None:
            _shared_limiter = limiter_from_settings(settings)
        limiter = _shared_limiter
    return EbayMarketplaceAdapter(settings, limiter=limiter, token_cache=_shared_tokens)


class EbayMarketplaceAdapter:
    """Адаптер eBay Sandbox: Taxonomy/Metadata/Account/Catalog/Inventory/Media/Feed."""

    marketplace_code = "ebay"

    def __init__(
        self,
        settings: Settings,
        *,
        http_client: httpx.Client | None = None,
        limiter: EbayRateLimiter | None = None,
        token_cache: dict[str, CachedToken] | None = None,
        clock: Callable[[], datetime] | None = None,
        upload_media: bool = True,
    ) -> None:
        assert_sandbox_environment(settings)
        self.settings = settings
        self.marketplace_id = settings.ebay_sandbox_marketplace_id
        self._owns_client = http_client is None
        self._client = http_client or httpx.Client(timeout=settings.ebay_http_timeout_seconds)
        self._clock = clock or (lambda: datetime.now(UTC))
        self._upload_media = upload_media
        self.limiter = limiter or limiter_from_settings(settings)
        self.tokens = EbayTokenProvider.from_settings(settings, self._client, cache=token_cache)
        self.http = EbayHttp(
            client=self._client,
            tokens=self.tokens,
            limiter=self.limiter,
            marketplace_id=self.marketplace_id,
            timeout=settings.ebay_http_timeout_seconds,
        )
        self.taxonomy = TaxonomyApi(self.http)
        self.metadata = MetadataApi(self.http)
        self.account = AccountApi(self.http)
        self.catalog = CatalogApi(self.http)
        self.inventory = InventoryApi(self.http)
        self.media = MediaApi(self.http)
        self.feed = FeedApi(self.http)
        self._publish = PublishOrchestrator(self)

    # --- жизненный цикл и подключение ---

    def close(self) -> None:
        """Закрывает собственный httpx-клиент."""
        if self._owns_client:
            self._client.close()

    @property
    def is_connected(self) -> bool:
        """Есть ключи приложения и refresh token пользователя (минимум для публикации)."""
        return self.tokens.has_user_authorization

    def connection_status(self) -> dict[str, Any]:
        """Безопасное описание подключения (без секретов)."""
        return {
            "environment": "sandbox",
            "marketplace_id": self.marketplace_id,
            "application_credentials": self.tokens.has_application_credentials,
            "user_authorization": self.tokens.has_user_authorization,
            "connected": self.is_connected,
        }

    # --- методы Taxonomy / Metadata / Account / Catalog / Media ---

    def get_category_suggestions(self, query: str) -> list[Any]:
        """Taxonomy: кандидаты категорий по тексту."""
        return self.taxonomy.category_suggestions(query)

    def get_leaf_categories(self, category_id: str) -> list[Any]:
        """Taxonomy: листовые категории поддерева."""
        return self.taxonomy.leaf_categories(category_id)

    def get_category_aspects(self, category_id: str) -> list[Any]:
        """Taxonomy: aspects категории."""
        return self.taxonomy.item_aspects(category_id)

    def get_listing_metadata(self, category_id: str) -> dict[str, Any]:
        """Metadata: условия, поддержка вариаций и регуляторные требования категории."""
        return {
            "item_conditions": self.metadata.item_condition_policies([category_id]),
            "supports_variations": self.metadata.supports_variations(category_id),
            "regulatory": self.metadata.regulatory_requirements([category_id]),
        }

    def get_seller_account(self) -> dict[str, Any]:
        """Account: привилегии, программы, policies и inventory locations продавца."""
        policies = self.account.policies()
        return {
            "privileges": self.account.seller_privileges(),
            "opted_in_programs": sorted(self.account.opted_in_programs()),
            "policies": policies.model_dump(),
            "locations": self.account.inventory_locations(),
        }

    def search_catalog(
        self, *, gtin: str | None = None, mpn: str | None = None, aspect_filter: str | None = None
    ) -> CatalogSearchResult:
        """Catalog: кандидаты по GTIN/MPN (на неподдерживаемых площадках — пропуск без ошибки)."""
        return self.catalog.search_candidates(gtin=gtin, mpn=mpn, aspect_filter=aspect_filter)

    def confirm_epid(
        self, draft: ListingDraft, candidate: CatalogCandidate, *, confirmed_by_user: bool
    ) -> ListingDraft:
        """Применяет ePID только после подтверждения пользователем."""
        return apply_confirmed_epid(draft, candidate, confirmed_by_user=confirmed_by_user)

    def get_listing_fees(self, offer_ids: list[str]) -> list[dict[str, Any]]:
        """Inventory: предварительные сборы по offers."""
        return self.inventory.get_listing_fees(offer_ids)

    # --- readiness ---

    def _local_context(self) -> ReadinessContext:
        return ReadinessContext(
            now=self._clock(), min_media_remaining_seconds=self.settings.ebay_media_min_remaining_seconds
        )

    def validate_listing(self, draft: ListingDraft, *, current_card_version: int | None = None) -> ReadinessReport:
        """Локальная проверка без сетевых вызовов."""
        return check_readiness(draft, self._local_context(), current_card_version=current_card_version)

    def readiness(self, draft: ListingDraft, *, current_card_version: int | None = None) -> ReadinessReport:
        """Локальные проверки + обязательные aspects (Taxonomy) + policies/locations (Account)."""
        context = self._local_context()
        if not self.is_connected:
            context.extra_issues.append(
                ReadinessIssue(
                    code=MarketplaceErrorCode.CONNECTION_REQUIRED.value,
                    message="Подключение к eBay Sandbox не настроено (ключи и refresh token).",
                )
            )
            return check_readiness(draft, context, current_card_version=current_card_version)
        if draft.category_id:
            context.required_aspects = self.taxonomy.item_aspects(draft.category_id, draft.marketplace_id)
        policies: PolicySet = self.account.policies(draft.marketplace_id)
        context.fulfillment_policy_ids = set(policies.fulfillment)
        context.payment_policy_ids = set(policies.payment)
        context.return_policy_ids = set(policies.returns)
        context.location_keys = {
            str(item.get("merchantLocationKey"))
            for item in self.account.inventory_locations()
            if item.get("merchantLocationKey")
        }
        return check_readiness(draft, context, current_card_version=current_card_version)

    # --- publish ---

    def publish(
        self, draft: ListingDraft, *, idempotency_key: str, current_card_version: int | None = None
    ) -> PublishResult:
        """Публикует single-SKU или вариативный листинг и подтверждает результат read-back."""
        return self._publish.publish(draft, idempotency_key=idempotency_key, current_card_version=current_card_version)

    # --- get_publication ---

    def get_publication(self, ref: PublicationRef) -> PublicationSnapshot:
        """Читает фактическое состояние на eBay (для реконсиляции `UNCONFIRMED` и восстановления worker)."""
        if not self.is_connected:
            raise ConnectionRequiredError()
        offers: list[OfferReadback] = []
        images: list[str] = []
        quantity: int | None = None
        if ref.inventory_item_group_key:
            group = self.inventory.get_inventory_item_group(ref.inventory_item_group_key)
            if group is not None:
                images = group.image_urls
                for variant_sku in group.variant_skus:
                    offers.extend(self.inventory.find_offers(variant_sku, ref.marketplace_id))
        else:
            if ref.offer_id:
                offer = self.inventory.get_offer(ref.offer_id)
                offers = [offer] if offer else []
            elif ref.sku:
                offers = self.inventory.find_offers(ref.sku, ref.marketplace_id)
            sku = ref.sku or (offers[0].sku if offers else None)
            if sku:
                item = self.inventory.get_inventory_item(sku)
                if item is not None:
                    images, quantity = item.image_urls, item.quantity
        return PublicationSnapshot(
            found=bool(offers),
            status=self._snapshot_status(offers),
            listing_id=next((o.listing_id for o in offers if o.listing_id), None),
            offers=[
                {"offer_id": o.offer_id, "sku": o.sku, "status": o.status, "listing_id": o.listing_id} for o in offers
            ],
            image_urls=images,
            quantity=quantity,
            checked_at=self._clock(),
        )

    @staticmethod
    def _snapshot_status(offers: list[OfferReadback]) -> PublicationStatus:
        if not offers:
            return PublicationStatus.NOT_SUBMITTED
        published = [o for o in offers if o.status == "PUBLISHED" and o.listing_id]
        if len(published) == len(offers):
            return PublicationStatus.PUBLISHED
        if published:
            return PublicationStatus.UNCONFIRMED
        return PublicationStatus.SUBMITTED
