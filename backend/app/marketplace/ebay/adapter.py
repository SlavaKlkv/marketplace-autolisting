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
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
import math
import threading
from typing import Any

import httpx

from app.config import Settings
from app.marketplace.base import (
    ConnectionRequiredError,
    ListingDraft,
    MarketplaceApiError,
    MarketplaceErrorCode,
    MarketplaceTimeoutError,
    PublicationRef,
    PublicationSnapshot,
    PublishResult,
    RateLimitExceededError,
    ReadinessIssue,
    ReadinessReport,
    SkuOutcome,
    compute_fingerprint,
)
from app.marketplace.ebay.apis import AccountApi, MetadataApi, PolicySet, TaxonomyApi
from app.marketplace.ebay.auth import CachedToken, EbayTokenProvider, assert_sandbox_environment
from app.marketplace.ebay.catalog import CatalogApi, CatalogCandidate, CatalogSearchResult, apply_confirmed_epid
from app.marketplace.ebay.feed import FeedApi
from app.marketplace.ebay.http import EbayHttp
from app.marketplace.ebay.inventory import (
    InventoryApi,
    InventoryItemReadback,
    OfferReadback,
    build_group_payload,
    build_inventory_item_payload,
    build_offer_payload,
    build_variant_item_payload,
    format_price,
)
from app.marketplace.ebay.media import (
    MediaApi,
    build_manifest,
    check_reachability,
    is_eps_url,
)
from app.marketplace.ebay.rate_limit import DEFAULT_BUCKET, EbayRateLimiter, OperationReservation, RateLimitRule
from app.marketplace.ebay.readiness import ReadinessContext, check_readiness
from app.schemas.enums import PublicationStatus

BUCKET_INVENTORY = "inventory"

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


@dataclass(slots=True)
class _PublishState:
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
        base: dict[str, Any] = {
            "marketplace_id": draft.marketplace_id,
            "idempotency_key": idempotency_key,
            "fingerprint": compute_fingerprint(draft),
        }
        if not self.is_connected:
            return PublishResult(
                status=PublicationStatus.FAILED,
                error_code=MarketplaceErrorCode.CONNECTION_REQUIRED.value,
                message="Подключение к eBay Sandbox не настроено; экспорт вместо публикации не выполняется.",
                **base,
            )
        state = _PublishState()
        try:
            report = self.readiness(draft, current_card_version=current_card_version)
            if report.blocking:
                return self._blocked_result(report, base)
            payload_draft, media_issues = self._prepare_media(draft, state)
            if media_issues:
                return PublishResult(
                    status=PublicationStatus.FAILED,
                    error_code=MarketplaceErrorCode.MEDIA_REJECTED.value,
                    message="Медиа не прошли проверку: " + "; ".join(i.code for i in media_issues),
                    issues=media_issues,
                    **base,
                )
            with self.limiter.reserve(BUCKET_INVENTORY, self._clamp(self._reservation_size(draft))) as reservation:
                if payload_draft.is_variation:
                    return self._publish_variation(payload_draft, state, reservation, base)
                return self._publish_single(payload_draft, state, reservation, base)
        except ConnectionRequiredError:
            return PublishResult(
                status=PublicationStatus.FAILED,
                error_code=MarketplaceErrorCode.CONNECTION_REQUIRED.value,
                message="Подключение к eBay Sandbox не настроено.",
                **base,
            )
        except RateLimitExceededError as exc:
            return self._failure(state, base, MarketplaceErrorCode.RATE_LIMITED.value, exc.message, retryable=True)
        except MarketplaceTimeoutError as exc:
            if state.stage == "publish" and exc.request_sent:
                return self._unconfirmed(
                    state,
                    base,
                    MarketplaceErrorCode.PUBLISH_UNCONFIRMED.value,
                    "Таймаут при публикации: результат неизвестен. Проверьте через get_publication.",
                )
            return self._failure(state, base, MarketplaceErrorCode.TIMEOUT.value, exc.message, retryable=True)
        except MarketplaceApiError as exc:
            if state.stage == "publish" and exc.status_code >= 500:
                return self._unconfirmed(
                    state,
                    base,
                    MarketplaceErrorCode.PUBLISH_UNCONFIRMED.value,
                    f"eBay вернул {exc.status_code} при публикации.",
                )
            code = (
                MarketplaceErrorCode.RATE_LIMITED.value
                if exc.status_code == 429
                else MarketplaceErrorCode.API_ERROR.value
            )
            return self._failure(state, base, code, exc.message, retryable=exc.retryable)

    # --- публикация: вспомогательные ---

    @staticmethod
    def _reservation_size(draft: ListingDraft) -> int:
        """Оценка числа вызовов inventory-сценария (ограничивается минимальным лимитом корзины)."""
        count = max(1, len(draft.variants))
        estimate = 7 if not draft.is_variation else 5 + 4 * count + 2 * math.ceil(count / 25)
        return estimate

    def _clamp(self, estimate: int) -> int:
        return min(estimate, min(rule.limit for rule in self.limiter.rules_for(BUCKET_INVENTORY)))

    def _blocked_result(self, report: ReadinessReport, base: dict[str, Any]) -> PublishResult:
        codes = {issue.code for issue in report.blocking}
        if MarketplaceErrorCode.FINGERPRINT_CONFLICT.value in codes:
            code = MarketplaceErrorCode.FINGERPRINT_CONFLICT.value
        elif MarketplaceErrorCode.VERSION_CONFLICT.value in codes:
            code = MarketplaceErrorCode.VERSION_CONFLICT.value
        elif MarketplaceErrorCode.CONNECTION_REQUIRED.value in codes:
            code = MarketplaceErrorCode.CONNECTION_REQUIRED.value
        else:
            code = MarketplaceErrorCode.READINESS_FAILED.value
        return PublishResult(
            status=PublicationStatus.FAILED,
            error_code=code,
            message="Публикация заблокирована: " + ", ".join(sorted(codes)),
            issues=report.issues,
            **base,
        )

    def _failure(
        self, state: _PublishState, base: dict[str, Any], code: str, message: str, *, retryable: bool = False
    ) -> PublishResult:
        return PublishResult(
            status=PublicationStatus.FAILED,
            error_code=code,
            message=message,
            retryable=retryable,
            inventory_item_skus=state.skus,
            inventory_item_group_key=state.group_key,
            offer_ids=state.offer_ids,
            sku_results=state.outcomes,
            warnings=state.warnings,
            **base,
        )

    def _unconfirmed(self, state: _PublishState, base: dict[str, Any], code: str, message: str) -> PublishResult:
        return PublishResult(
            status=PublicationStatus.UNCONFIRMED,
            error_code=code,
            message=message,
            retryable=True,
            listing_id=state.listing_id,
            inventory_item_skus=state.skus,
            inventory_item_group_key=state.group_key,
            offer_ids=state.offer_ids,
            image_urls=state.image_urls,
            sku_results=state.outcomes,
            warnings=state.warnings,
            listing_fees=state.fees,
            **base,
        )

    def _partial(
        self, state: _PublishState, base: dict[str, Any], failed: list[SkuOutcome], total: int
    ) -> PublishResult:
        some_ok = len(failed) < total
        return PublishResult(
            status=PublicationStatus.FAILED,
            error_code=MarketplaceErrorCode.PARTIAL_SUCCESS.value if some_ok else MarketplaceErrorCode.API_ERROR.value,
            message=f"Ошибки по {len(failed)} из {total} SKU на шаге {state.stage}; группа не опубликована.",
            retryable=True,
            partial=some_ok,
            inventory_item_skus=state.skus,
            inventory_item_group_key=state.group_key,
            offer_ids=state.offer_ids,
            sku_results=state.outcomes,
            warnings=state.warnings,
            **base,
        )

    def _prepare_media(self, draft: ListingDraft, state: _PublishState) -> tuple[ListingDraft, list[ReadinessIssue]]:
        """Проверяет доступность URL и (опционально) загружает файлы в EPS через Media API."""
        state.stage = "media"
        urls = list(dict.fromkeys([*draft.image_urls, *(u for v in draft.variants for u in v.image_urls)]))
        manifest = build_manifest(urls)
        issues = check_reachability(self._client, manifest, timeout=self.settings.ebay_http_timeout_seconds)
        if issues:
            return draft, issues
        mapping: dict[str, str] = {}
        if self._upload_media:
            for url in urls:
                mapping[url] = url if is_eps_url(url) else self.media.create_image_from_url(url).eps_url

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

    # --- single SKU ---

    def _publish_single(
        self, draft: ListingDraft, state: _PublishState, res: OperationReservation, base: dict[str, Any]
    ) -> PublishResult:
        sku = draft.sku
        state.skus = [sku]
        language = draft.content_language
        state.stage = "inventory_item"
        self.inventory.put_inventory_item(sku, build_inventory_item_payload(draft), language=language, reservation=res)
        state.outcomes.append(SkuOutcome(sku=sku, step="inventory_item", ok=True))

        state.stage = "offer"
        offer_payload = build_offer_payload(draft, sku=sku, price=format_price(draft.price), quantity=draft.quantity)
        existing = next(iter(self.inventory.find_offers(sku, draft.marketplace_id, reservation=res)), None)
        if existing is None:
            offer_id = self.inventory.create_offer(offer_payload, language=language, reservation=res)
            status = "UNPUBLISHED"
        else:
            offer_id = existing.offer_id
            status = existing.status
            self.inventory.update_offer(offer_id, offer_payload, language=language, reservation=res)
        state.offer_ids[sku] = offer_id
        state.outcomes.append(SkuOutcome(sku=sku, step="offer", ok=True, offer_id=offer_id))

        if status == "PUBLISHED" and existing is not None and existing.listing_id:
            state.listing_id = existing.listing_id
            state.warnings.append("Offer уже опубликован: повторная публикация пропущена, выполнен read-back.")
        else:
            state.stage = "fees"
            try:
                state.fees = self.inventory.get_listing_fees([offer_id], reservation=res)
            except MarketplaceApiError as exc:
                state.warnings.append(f"getListingFees недоступен: HTTP {exc.status_code}")
            state.stage = "publish"
            state.listing_id = self.inventory.publish_offer(offer_id, reservation=res)

        state.stage = "readback"
        mismatches = self._verify_single(draft, state, res)
        return self._finish(draft, state, base, mismatches)

    def _verify_single(self, draft: ListingDraft, state: _PublishState, res: OperationReservation) -> list[str]:
        mismatches: list[str] = []
        sku = draft.sku
        offer = self.inventory.get_offer(state.offer_ids[sku], reservation=res)
        item = self.inventory.get_inventory_item(sku, reservation=res)
        mismatches.extend(
            self._compare_offer(
                offer, listing_id=state.listing_id, price=draft.price, currency=draft.currency, quantity=draft.quantity
            )
        )
        mismatches.extend(self._compare_item(item, draft.image_urls, draft.quantity, sku))
        return mismatches

    # --- вариативный листинг ---

    def _publish_variation(
        self, draft: ListingDraft, state: _PublishState, res: OperationReservation, base: dict[str, Any]
    ) -> PublishResult:
        language = draft.content_language
        state.group_key = draft.sku
        state.skus = [variant.sku for variant in draft.variants]
        total = len(draft.variants)

        state.stage = "inventory_item"
        results = self.inventory.bulk_put_inventory_items(
            [(variant.sku, build_variant_item_payload(draft, variant)) for variant in draft.variants],
            language=language,
            reservation=res,
        )
        outcomes = self._outcomes_from_bulk(results, "inventory_item", state.skus)
        state.outcomes.extend(outcomes)
        failed = [o for o in outcomes if not o.ok]
        if failed:
            return self._partial(state, base, failed, total)

        state.stage = "group"
        self.inventory.put_inventory_item_group(
            draft.sku, build_group_payload(draft), language=language, reservation=res
        )

        state.stage = "offer"
        to_create: list[dict[str, Any]] = []
        live_listing_ids: set[str | None] = set()
        for variant in draft.variants:
            price = variant.price if variant.price is not None else draft.price
            payload = build_offer_payload(draft, sku=variant.sku, price=format_price(price), quantity=variant.quantity)
            existing = next(iter(self.inventory.find_offers(variant.sku, draft.marketplace_id, reservation=res)), None)
            if existing is None:
                to_create.append(payload)
            else:
                self.inventory.update_offer(existing.offer_id, payload, language=language, reservation=res)
                state.offer_ids[variant.sku] = existing.offer_id
                live_listing_ids.add(existing.listing_id if existing.status == "PUBLISHED" else None)
                state.outcomes.append(SkuOutcome(sku=variant.sku, step="offer", ok=True, offer_id=existing.offer_id))
        if to_create:
            created = self.inventory.bulk_create_offers(to_create, language=language, reservation=res)
            offer_outcomes = self._outcomes_from_bulk(created, "offer", [p["sku"] for p in to_create])
            state.outcomes.extend(offer_outcomes)
            for result in created:
                if result.ok and result.offer_id:
                    state.offer_ids[result.key] = result.offer_id
            failed = [o for o in offer_outcomes if not o.ok]
            if failed:
                return self._partial(state, base, failed, total)

        already_live = not to_create and len(live_listing_ids) == 1 and None not in live_listing_ids
        if already_live:
            state.listing_id = next(iter(live_listing_ids))
            state.warnings.append("Группа уже опубликована: повторная публикация пропущена, выполнен read-back.")
        else:
            state.stage = "fees"
            try:
                state.fees = self.inventory.get_listing_fees(list(state.offer_ids.values()), reservation=res)
            except MarketplaceApiError as exc:
                state.warnings.append(f"getListingFees недоступен: HTTP {exc.status_code}")
            state.stage = "publish"
            state.listing_id = self.inventory.publish_group(draft.sku, draft.marketplace_id, reservation=res)

        state.stage = "readback"
        mismatches = self._verify_variation(draft, state, res)
        return self._finish(draft, state, base, mismatches)

    @staticmethod
    def _outcomes_from_bulk(results: list[Any], step: str, expected_keys: list[str]) -> list[SkuOutcome]:
        by_key = {result.key: result for result in results}
        outcomes: list[SkuOutcome] = []
        for key in expected_keys:
            result = by_key.get(key)
            if result is None:
                outcomes.append(
                    SkuOutcome(
                        sku=key, step=step, ok=False, error_code="MISSING_RESPONSE", message="Нет строки в ответе bulk."
                    )
                )
            elif result.ok:
                outcomes.append(SkuOutcome(sku=key, step=step, ok=True, offer_id=result.offer_id))
            else:
                outcomes.append(
                    SkuOutcome(
                        sku=key, step=step, ok=False, error_code=str(result.status_code), message=result.error_message
                    )
                )
        return outcomes

    def _verify_variation(self, draft: ListingDraft, state: _PublishState, res: OperationReservation) -> list[str]:
        mismatches: list[str] = []
        group = self.inventory.get_inventory_item_group(draft.sku, reservation=res)
        if group is None:
            mismatches.append("inventory item group не найден")
        else:
            if group.image_urls != draft.image_urls:
                mismatches.append("imageUrls группы не совпадают")
            if set(group.variant_skus) != {v.sku for v in draft.variants}:
                mismatches.append("variantSkus группы не совпадают")
        for variant in draft.variants:
            price = variant.price if variant.price is not None else draft.price
            offer = self.inventory.get_offer(state.offer_ids[variant.sku], reservation=res)
            item = self.inventory.get_inventory_item(variant.sku, reservation=res)
            mismatches.extend(
                self._compare_offer(
                    offer, listing_id=state.listing_id, price=price, currency=draft.currency, quantity=variant.quantity
                )
            )
            mismatches.extend(
                self._compare_item(item, variant.image_urls or draft.image_urls, variant.quantity, variant.sku)
            )
        return mismatches

    # --- сверка read-back ---

    @staticmethod
    def _compare_offer(
        offer: OfferReadback | None, *, listing_id: str | None, price: Any, currency: str, quantity: int
    ) -> list[str]:
        if offer is None:
            return ["offer не найден при read-back"]
        problems: list[str] = []
        label = f"offer {offer.sku or offer.offer_id}"
        if offer.status != "PUBLISHED":
            problems.append(f"{label}: статус {offer.status!r}, ожидался PUBLISHED")
        if not listing_id or offer.listing_id != listing_id:
            problems.append(f"{label}: listingId {offer.listing_id!r} не совпал с {listing_id!r}")
        if offer.price is None or format_price(price) != format_price(_to_decimal(offer.price)):
            problems.append(f"{label}: цена {offer.price!r} не совпала с подтверждённой")
        if offer.currency != currency:
            problems.append(f"{label}: валюта {offer.currency!r} не совпала с {currency!r}")
        if offer.quantity != quantity:
            problems.append(f"{label}: количество {offer.quantity!r} не совпало с {quantity!r}")
        return problems

    @staticmethod
    def _compare_item(
        item: InventoryItemReadback | None, expected_images: list[str], quantity: int, sku: str
    ) -> list[str]:
        if item is None:
            return [f"inventory item {sku} не найден при read-back"]
        problems: list[str] = []
        if item.image_urls != expected_images:
            problems.append(f"{sku}: imageUrls не совпали с манифестом")
        if item.quantity != quantity:
            problems.append(f"{sku}: quantity {item.quantity!r} не совпало с {quantity!r}")
        return problems

    def _finish(
        self, draft: ListingDraft, state: _PublishState, base: dict[str, Any], mismatches: list[str]
    ) -> PublishResult:
        if mismatches:
            return self._unconfirmed(
                state,
                base,
                MarketplaceErrorCode.READBACK_MISMATCH.value,
                "Read-back не подтвердил публикацию: " + "; ".join(mismatches),
            )
        return PublishResult(
            status=PublicationStatus.PUBLISHED,
            listing_id=state.listing_id,
            inventory_item_skus=state.skus,
            inventory_item_group_key=state.group_key,
            offer_ids=state.offer_ids,
            image_urls=state.image_urls,
            sku_results=state.outcomes,
            warnings=state.warnings,
            listing_fees=state.fees,
            confirmed_via_readback=True,
            **base,
        )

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


def _to_decimal(value: str) -> Decimal:
    try:
        return Decimal(value)
    except InvalidOperation:
        return Decimal("NaN")
