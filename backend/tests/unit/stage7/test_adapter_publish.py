"""Публикация через EbayMarketplaceAdapter: single/variation, read-back, сбои и восстановление."""

from __future__ import annotations

from decimal import Decimal

import httpx
import respx

from app.marketplace.base import PublicationRef
from app.marketplace.ebay.adapter import EbayMarketplaceAdapter
from app.schemas.enums import PublicationStatus
from tests.unit.stage7.conftest import CDN, make_draft, make_variation_draft
from tests.unit.stage7.fake_ebay import EPS_BASE, FakeEbay


def test_publish_single_sku_confirmed_by_readback(adapter: EbayMarketplaceAdapter, fake: FakeEbay) -> None:
    """Single SKU: PUT item → offer → fees → publish → read-back (listingId, imageUrls, цена)."""
    result = adapter.publish(make_draft(), idempotency_key="k1")

    assert result.status is PublicationStatus.PUBLISHED
    assert result.confirmed_via_readback is True
    assert result.listing_id == "LST1"
    assert result.offer_ids == {"SKU-1": "OFF1"}
    # изображения загружены в EPS и в read-back сверены с EPS-URL
    assert result.image_urls == [f"{EPS_BASE}/IMG1.jpg", f"{EPS_BASE}/IMG2.jpg"]
    assert fake.items["SKU-1"]["product"]["imageUrls"] == result.image_urls
    assert fake.offers["OFF1"]["pricingSummary"]["price"] == {"value": "19.99", "currency": "USD"}
    assert fake.offers["OFF1"]["availableQuantity"] == 3
    assert result.listing_fees
    assert fake.count("POST", "/publish") == 1
    assert result.fingerprint == make_draft().approved_fingerprint


def test_publish_single_without_media_upload_uses_original_urls(fake: FakeEbay, router: respx.MockRouter) -> None:
    """При `upload_media=False` Media API не вызывается, read-back сверяется с исходными HTTPS URL."""
    from app.marketplace.ebay.adapter import EbayMarketplaceAdapter
    from tests.unit.stage7.conftest import NOW, make_settings

    adapter = EbayMarketplaceAdapter(make_settings(), clock=lambda: NOW, upload_media=False)
    result = adapter.publish(make_draft(), idempotency_key="k1")
    adapter.close()

    assert result.status is PublicationStatus.PUBLISHED
    assert result.image_urls == [f"{CDN}/1.jpg", f"{CDN}/2.jpg"]
    assert not [p for _, p in fake.calls if "/commerce/media/" in p]


def test_publish_is_idempotent_and_recovers_published_offer(adapter: EbayMarketplaceAdapter, fake: FakeEbay) -> None:
    """Повтор (восстановление после потери worker) не публикует второй раз, а подтверждает read-back."""
    draft = make_draft()
    first = adapter.publish(draft, idempotency_key="k1")
    second = adapter.publish(draft, idempotency_key="k1")

    assert second.status is PublicationStatus.PUBLISHED
    assert second.listing_id == first.listing_id
    assert fake.count("POST", "/publish") == 1
    assert fake.paths("POST").count("/sell/inventory/v1/offer") == 1  # createOffer только один раз
    assert any("уже опубликован" in w for w in second.warnings)


def test_publish_variation_group(adapter: EbayMarketplaceAdapter, fake: FakeEbay) -> None:
    """Вариативный листинг: bulk items → group → bulk offers → publish group → read-back."""
    result = adapter.publish(make_variation_draft(), idempotency_key="v1")

    assert result.status is PublicationStatus.PUBLISHED
    assert result.inventory_item_group_key == "GROUP-1"
    assert set(result.offer_ids) == {"SKU-RED", "SKU-BLUE"}
    group = fake.groups["GROUP-1"]
    assert group["variantSkus"] == ["SKU-RED", "SKU-BLUE"]
    assert group["variesBy"]["specifications"] == [{"name": "Color", "values": ["Red", "Blue"]}]
    assert group["variesBy"]["aspectsImageVariesBy"] == ["Color"]
    assert fake.offers["OFF1"]["pricingSummary"]["price"]["value"] == "20.00"
    assert fake.offers["OFF2"]["pricingSummary"]["price"]["value"] == "21.00"
    assert fake.count("POST", "publish_by_inventory_item_group") == 1
    assert result.confirmed_via_readback is True


def test_publish_variation_partial_success_blocks_group_publish(
    adapter: EbayMarketplaceAdapter, fake: FakeEbay
) -> None:
    """Часть SKU отклонена: группа не публикуется, `partial=True`, результат по SKU сохранён."""
    fake.fail_item_skus = {"SKU-BLUE"}
    result = adapter.publish(make_variation_draft(), idempotency_key="v1")

    assert result.status is PublicationStatus.FAILED
    assert result.error_code == "PARTIAL_SUCCESS"
    assert result.partial is True
    assert result.retryable is True
    by_sku = {o.sku: o for o in result.sku_results}
    assert by_sku["SKU-RED"].ok is True
    assert by_sku["SKU-BLUE"].ok is False
    assert "SKU-BLUE" in {o.sku for o in result.sku_results if not o.ok}
    assert fake.count("POST", "publish_by_inventory_item_group") == 0


def test_publish_variation_all_items_failed_is_not_partial(adapter: EbayMarketplaceAdapter, fake: FakeEbay) -> None:
    """Если упали все SKU — это обычная ошибка API, не partial."""
    fake.fail_item_skus = {"SKU-RED", "SKU-BLUE"}
    result = adapter.publish(make_variation_draft(), idempotency_key="v1")

    assert result.error_code == "API_ERROR"
    assert result.partial is False


def test_publish_variation_partial_offers(adapter: EbayMarketplaceAdapter, fake: FakeEbay) -> None:
    """Partial success на шаге offers: создан offer для одного SKU, группа не опубликована."""
    fake.fail_offer_skus = {"SKU-BLUE"}
    result = adapter.publish(make_variation_draft(), idempotency_key="v1")

    assert result.error_code == "PARTIAL_SUCCESS"
    assert result.offer_ids == {"SKU-RED": "OFF1"}
    assert fake.count("POST", "publish_by_inventory_item_group") == 0


def test_publish_variation_recovery_skips_second_group_publish(adapter: EbayMarketplaceAdapter, fake: FakeEbay) -> None:
    """Повтор для уже опубликованной группы подтверждает read-back без повторного publish."""
    draft = make_variation_draft()
    adapter.publish(draft, idempotency_key="v1")
    again = adapter.publish(draft, idempotency_key="v1")

    assert again.status is PublicationStatus.PUBLISHED
    assert fake.count("POST", "publish_by_inventory_item_group") == 1


def test_publish_timeout_after_send_is_unconfirmed_and_reconcilable(
    adapter: EbayMarketplaceAdapter, fake: FakeEbay
) -> None:
    """Таймаут publishOffer → UNCONFIRMED; eBay успел опубликовать → get_publication подтверждает."""
    fake.publish_error = httpx.ReadTimeout("slow")
    fake.publish_commits_before_error = True
    result = adapter.publish(make_draft(), idempotency_key="k1")

    assert result.status is PublicationStatus.UNCONFIRMED
    assert result.error_code == "PUBLISH_UNCONFIRMED"
    assert result.retryable is True
    assert result.confirmed_via_readback is False

    snapshot = adapter.get_publication(PublicationRef(sku="SKU-1", offer_id=result.offer_ids["SKU-1"]))
    assert snapshot.found is True
    assert snapshot.status is PublicationStatus.PUBLISHED
    assert snapshot.listing_id == "LST1"
    assert snapshot.quantity == 3

    # повтор доводит до подтверждённого состояния без второго publish
    retry = adapter.publish(make_draft(), idempotency_key="k1")
    assert retry.status is PublicationStatus.PUBLISHED
    assert fake.count("POST", "/publish") == 1


def test_publish_5xx_on_publish_is_unconfirmed(adapter: EbayMarketplaceAdapter, fake: FakeEbay) -> None:
    """HTTP 5xx на publish — исход неизвестен, поэтому UNCONFIRMED."""
    fake.publish_status = 503
    result = adapter.publish(make_draft(), idempotency_key="k1")

    assert result.status is PublicationStatus.UNCONFIRMED


def test_publish_4xx_on_publish_is_failed(adapter: EbayMarketplaceAdapter, fake: FakeEbay) -> None:
    """HTTP 4xx на publish — понятный отказ: FAILED/API_ERROR."""
    fake.publish_status = 400
    result = adapter.publish(make_draft(), idempotency_key="k1")

    assert result.status is PublicationStatus.FAILED
    assert result.error_code == "API_ERROR"
    assert result.retryable is False


def test_publish_connect_timeout_before_send_is_failed_retryable(
    adapter: EbayMarketplaceAdapter, fake: FakeEbay, router: respx.MockRouter
) -> None:
    """Ошибка соединения до отправки — безопасный FAILED/TIMEOUT, не UNCONFIRMED."""
    fake.overrides.append(("PUT", r"/sell/inventory/v1/inventory_item/.*", httpx.ConnectTimeout("no route")))
    result = adapter.publish(make_draft(), idempotency_key="k1")

    assert result.status is PublicationStatus.FAILED
    assert result.error_code == "TIMEOUT"
    assert result.retryable is True


def test_publish_timeout_on_earlier_step_is_failed(
    adapter: EbayMarketplaceAdapter, fake: FakeEbay, router: respx.MockRouter
) -> None:
    """Таймаут на PUT inventory item не публиковал ничего, поэтому FAILED/TIMEOUT."""
    fake.overrides.append(("PUT", r".*", httpx.ReadTimeout("slow")))
    result = adapter.publish(make_draft(), idempotency_key="k1")

    assert result.status is PublicationStatus.FAILED
    assert result.error_code == "TIMEOUT"


def test_publish_readback_mismatch_is_unconfirmed(adapter: EbayMarketplaceAdapter, fake: FakeEbay) -> None:
    """Если GET inventory item не вернул imageUrls манифеста — публикация не подтверждена."""
    fake.drop_images_on_readback = True
    result = adapter.publish(make_draft(), idempotency_key="k1")

    assert result.status is PublicationStatus.UNCONFIRMED
    assert result.error_code == "READBACK_MISMATCH"
    assert "imageUrls" in (result.message or "")
    assert result.listing_id == "LST1"


def test_publish_variation_readback_mismatch(adapter: EbayMarketplaceAdapter, fake: FakeEbay) -> None:
    """Для группы расхождение imageUrls группы также даёт UNCONFIRMED."""
    fake.drop_images_on_readback = True
    result = adapter.publish(make_variation_draft(), idempotency_key="v1")

    assert result.status is PublicationStatus.UNCONFIRMED
    assert result.error_code == "READBACK_MISMATCH"


def test_publish_readback_detects_price_change(adapter: EbayMarketplaceAdapter, fake: FakeEbay) -> None:
    """Read-back сверяет подтверждённую цену, валюту и количество."""
    original = fake._publish_offer

    def tampered(offer_id: str) -> httpx.Response:
        response = original(offer_id)
        fake.offers[offer_id]["pricingSummary"]["price"]["value"] = "99.00"
        fake.offers[offer_id]["availableQuantity"] = 1
        return response

    fake._publish_offer = tampered  # type: ignore[method-assign]
    result = adapter.publish(make_draft(), idempotency_key="k1")

    assert result.error_code == "READBACK_MISMATCH"
    assert "цена" in (result.message or "")
    assert "количество" in (result.message or "")


def test_publish_fingerprint_conflict_blocks_without_http_writes(
    adapter: EbayMarketplaceAdapter, fake: FakeEbay
) -> None:
    """Карточка изменилась после согласования: FINGERPRINT_CONFLICT, ни одной записи в eBay."""
    draft = make_draft().model_copy(update={"title": "Changed after approval"})
    result = adapter.publish(draft, idempotency_key="k1")

    assert result.status is PublicationStatus.FAILED
    assert result.error_code == "FINGERPRINT_CONFLICT"
    assert any(issue.code == "FINGERPRINT_CONFLICT" for issue in result.issues)
    assert fake.paths("PUT") == []
    assert fake.count("POST", "/sell/inventory/v1/offer") == 0


def test_publish_version_conflict(adapter: EbayMarketplaceAdapter, fake: FakeEbay) -> None:
    """Версия карточки устарела (есть более новая): VERSION_CONFLICT блокирует публикацию."""
    result = adapter.publish(make_draft(), idempotency_key="k1", current_card_version=5)

    assert result.error_code == "VERSION_CONFLICT"
    assert fake.count("PUT", "inventory_item") == 0


def test_publish_blocked_by_readiness_errors(adapter: EbayMarketplaceAdapter, fake: FakeEbay) -> None:
    """Неподтверждённая цена и несуществующая policy блокируют публикацию (READINESS_FAILED)."""
    draft = make_draft(price_confirmed=False)
    draft = draft.model_copy(update={"policies": draft.policies.model_copy(update={"return_policy_id": "UNKNOWN"})})
    from app.marketplace.base import compute_fingerprint

    draft = draft.model_copy(update={"approved_fingerprint": compute_fingerprint(draft)})
    result = adapter.publish(draft, idempotency_key="k1")

    codes = {issue.code for issue in result.issues}
    assert result.error_code == "READINESS_FAILED"
    assert {"PRICE_NOT_CONFIRMED", "POLICY_NOT_FOUND"} <= codes
    assert fake.count("PUT", "inventory_item") == 0


def test_publish_blocked_when_required_aspect_missing(adapter: EbayMarketplaceAdapter, fake: FakeEbay) -> None:
    """Обязательный aspect категории (Brand) не заполнен — публикация заблокирована."""
    result = adapter.publish(make_draft(aspects={}), idempotency_key="k1")

    assert result.error_code == "READINESS_FAILED"
    assert any(i.code == "ASPECT_MISSING" for i in result.issues)


def test_publish_media_url_unreachable_is_rejected(
    adapter: EbayMarketplaceAdapter, fake: FakeEbay, router: respx.MockRouter
) -> None:
    """Недоступный URL (404) отклоняется до любых записей в eBay."""
    fake.cdn_status["/img/2.jpg"] = 404
    result = adapter.publish(make_draft(), idempotency_key="k1")

    assert result.error_code == "MEDIA_REJECTED"
    assert [i.code for i in result.issues] == ["MEDIA_URL_UNREACHABLE"]
    assert fake.count("PUT", "inventory_item") == 0


def test_publish_media_expired_presigned_url_is_rejected(adapter: EbayMarketplaceAdapter, fake: FakeEbay) -> None:
    """Истёкшая временная S3-ссылка блокирует публикацию (MEDIA_URL_EXPIRED) без обращений к CDN."""
    expired = f"{CDN}/1.jpg?X-Amz-Date=20261207T100000Z&X-Amz-Expires=900&X-Amz-Signature=abc"
    result = adapter.publish(make_draft(image_urls=[expired]), idempotency_key="k1")

    assert result.error_code == "READINESS_FAILED"
    assert any(i.code == "MEDIA_URL_EXPIRED" for i in result.issues)
    assert fake.count("PUT", "inventory_item") == 0


def test_publish_media_expiring_soon_is_rejected(adapter: EbayMarketplaceAdapter, fake: FakeEbay) -> None:
    """Ссылка, истекающая через 10 минут (< порога 15), отклоняется как MEDIA_URL_EXPIRING."""
    expiring = f"{CDN}/1.jpg?X-Amz-Date=20261207T115000Z&X-Amz-Expires=1200&X-Amz-Signature=abc"
    result = adapter.publish(make_draft(image_urls=[expiring]), idempotency_key="k1")

    assert any(i.code == "MEDIA_URL_EXPIRING" for i in result.issues)


def test_publish_media_localhost_is_rejected(adapter: EbayMarketplaceAdapter, fake: FakeEbay) -> None:
    """Dev-хранилище на 127.0.0.1 недоступно eBay: URL отклоняется."""
    result = adapter.publish(make_draft(image_urls=["https://127.0.0.1:9000/a.jpg"]), idempotency_key="k1")

    assert any(i.code == "MEDIA_URL_INVALID" for i in result.issues)


def test_publish_rate_limited_returns_retryable_failure(fake: FakeEbay) -> None:
    """Исчерпанная квота (ожидание дольше таймаута резерва): FAILED/RATE_LIMITED без записей в inventory."""
    from app.marketplace.ebay.adapter import EbayMarketplaceAdapter
    from app.marketplace.ebay.rate_limit import EbayRateLimiter, RateLimitRule
    from tests.unit.stage7.conftest import NOW, make_settings

    now = [0.0]
    limiter = EbayRateLimiter(
        {"default": (RateLimitRule(1000, 1.0), RateLimitRule(3, 3600.0))},
        clock=lambda: now[0],
        sleeper=lambda s: now.__setitem__(0, now[0] + s),
    )
    adapter = EbayMarketplaceAdapter(make_settings(), limiter=limiter, clock=lambda: NOW)
    result = adapter.publish(make_draft(), idempotency_key="k1")
    adapter.close()

    assert result.status is PublicationStatus.FAILED
    assert result.error_code == "RATE_LIMITED"
    assert result.retryable is True
    assert fake.count("PUT", "inventory_item") == 0


def test_publish_429_marks_rate_limited(
    adapter: EbayMarketplaceAdapter, fake: FakeEbay, router: respx.MockRouter
) -> None:
    """HTTP 429 от eBay: FAILED/RATE_LIMITED, лимитер штрафует корзину."""
    fake.overrides.append(("PUT", r".*", httpx.Response(429, headers={"Retry-After": "7"})))
    result = adapter.publish(make_draft(), idempotency_key="k1")

    assert result.error_code == "RATE_LIMITED"
    assert result.retryable is True


def test_publish_without_user_token_returns_connection_required(fake: FakeEbay) -> None:
    """Нет refresh token: CONNECTION_REQUIRED, сеть не используется, экспорт не подменяет публикацию."""
    from app.marketplace.ebay.adapter import EbayMarketplaceAdapter
    from tests.unit.stage7.conftest import make_settings

    adapter = EbayMarketplaceAdapter(make_settings(ebay_sandbox_refresh_token=""))
    result = adapter.publish(make_draft(), idempotency_key="k1")
    adapter.close()

    assert result.status is PublicationStatus.FAILED
    assert result.error_code == "CONNECTION_REQUIRED"
    assert fake.calls == []


def test_user_token_401_is_refreshed_once(adapter: EbayMarketplaceAdapter, fake: FakeEbay) -> None:
    """401 с истёкшим токеном: токен перевыпускается и запрос повторяется один раз."""
    fake.reject_first_user_token = True
    result = adapter.publish(make_draft(), idempotency_key="k1")

    assert result.status is PublicationStatus.PUBLISHED
    user_grants = [t for t in fake.token_calls if t["grant_type"] == "refresh_token"]
    assert len(user_grants) == 2


def test_get_publication_group_and_not_found(adapter: EbayMarketplaceAdapter, fake: FakeEbay) -> None:
    """Реконсиляция группы и ответ для неизвестного SKU."""
    adapter.publish(make_variation_draft(), idempotency_key="v1")
    group = adapter.get_publication(PublicationRef(inventory_item_group_key="GROUP-1"))
    assert group.found and group.status is PublicationStatus.PUBLISHED
    assert {o["sku"] for o in group.offers} == {"SKU-RED", "SKU-BLUE"}

    missing = adapter.get_publication(PublicationRef(sku="NOPE"))
    assert missing.found is False
    assert missing.status is PublicationStatus.NOT_SUBMITTED

    missing_group = adapter.get_publication(PublicationRef(inventory_item_group_key="NOPE"))
    assert missing_group.found is False


def test_get_publication_unpublished_and_mixed_statuses(adapter: EbayMarketplaceAdapter, fake: FakeEbay) -> None:
    """UNPUBLISHED offer → SUBMITTED; смесь PUBLISHED/UNPUBLISHED → UNCONFIRMED."""
    fake.publish_status = 400
    adapter.publish(make_draft(), idempotency_key="k1")
    snapshot = adapter.get_publication(PublicationRef(sku="SKU-1"))
    assert snapshot.status is PublicationStatus.SUBMITTED

    published = EbayMarketplaceAdapter._snapshot_status
    from app.marketplace.ebay.inventory import OfferReadback

    mixed = published(
        [
            OfferReadback(offer_id="1", sku="a", status="PUBLISHED", listing_id="L"),
            OfferReadback(offer_id="2", sku="b", status="UNPUBLISHED"),
        ]
    )
    assert mixed is PublicationStatus.UNCONFIRMED


def test_get_publication_requires_connection() -> None:
    """get_publication без подключения: CONNECTION_REQUIRED."""
    import pytest

    from app.marketplace.base import ConnectionRequiredError
    from app.marketplace.ebay.adapter import EbayMarketplaceAdapter
    from tests.unit.stage7.conftest import make_settings

    adapter = EbayMarketplaceAdapter(make_settings(ebay_sandbox_client_id=""))
    with pytest.raises(ConnectionRequiredError):
        adapter.get_publication(PublicationRef(sku="x"))
    adapter.close()


def test_publication_fields_mapping_matches_orm_columns(adapter: EbayMarketplaceAdapter) -> None:
    """Результат превращается в поля MarketplacePublication (имена совпадают с ORM)."""
    from app.models.reliability import MarketplacePublication

    draft = make_draft()
    result = adapter.publish(draft, idempotency_key="k1")
    fields = result.to_publication_fields(draft)

    columns = set(MarketplacePublication.__table__.columns.keys())
    assert set(fields) <= columns
    assert fields["publication_status"] == "PUBLISHED"
    assert fields["external_listing_id"] == "LST1"
    assert fields["approved_fingerprint"] == draft.approved_fingerprint
    assert fields["external_item_id"] == "SKU-1"
    assert fields["media_manifest"][0]["position"] == 0
    assert fields["error_details"] == {}


def test_price_decimal_formatting_in_offer(adapter: EbayMarketplaceAdapter, fake: FakeEbay) -> None:
    """Цена уходит строкой с двумя знаками, даже если в черновике `10.5`."""
    draft = make_draft(price=Decimal("10.5"))
    adapter.publish(draft, idempotency_key="k1")

    assert fake.offers["OFF1"]["pricingSummary"]["price"]["value"] == "10.50"
