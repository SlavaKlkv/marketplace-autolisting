# eBay Sandbox: интеграция, ограничения и рекомендации по mock (Этап 7)

Документ описывает `EbayMarketplaceAdapter` (`backend/app/marketplace/ebay/`) и то, что **нельзя** считать проверенным в eBay Sandbox.

## Что реализовано

| Слой | Модуль | Назначение |
| --- | --- | --- |
| Контракт | `app/marketplace/base.py` | `MarketplaceAdapter` (`validate_listing`, `readiness`, `publish`, `get_publication`), `ListingDraft`, `PublishResult`, коды ошибок |
| Mock | `app/marketplace/mock.py` | `MockMarketplaceAdapter` — **только unit-тесты** |
| OAuth | `ebay/auth.py` | client credentials (application token), refresh token (user token), consent URL, обмен authorization code, защита хоста |
| Лимитер | `ebay/rate_limit.py` | скользящие окна по корзинам, блокирующий `reserve()` (проверка и списание под одним `Lock`), `OperationReservation` с возвратом остатка |
| Readiness | `ebay/readiness.py` | обязательные aspects, policies/location, цена, количество, вариации, медиа, версия и fingerprint |
| API-клиенты | `ebay/apis.py`, `catalog.py`, `inventory.py`, `media.py`, `feed.py` | Taxonomy, Metadata, Account, Catalog, Inventory, Media, Sell Feed (заглушка), Listing GraphQL (описание) |
| Адаптер | `ebay/adapter.py` | публикация single SKU и вариативной группы с read-back |
| HTTP | `app/api/v1/marketplace.py` | `/api/v1/marketplace/ebay/{status,consent-url,readiness,publish,publications}` |

## Настройка Sandbox

Переменные окружения (`backend/app/config.py`): `EBAY_ENV=sandbox`, `EBAY_SANDBOX_CLIENT_ID`, `EBAY_SANDBOX_CLIENT_SECRET`, `EBAY_SANDBOX_DEV_ID`, `EBAY_SANDBOX_REDIRECT_URI` (RuName), `EBAY_SANDBOX_REFRESH_TOKEN`, `EBAY_SANDBOX_MARKETPLACE_ID`. Дополнительно: `EBAY_HTTP_TIMEOUT_SECONDS`, `EBAY_MEDIA_MIN_REMAINING_SECONDS`, `EBAY_RATE_LIMIT_PER_SECOND`, `EBAY_RATE_LIMIT_PER_DAY`.

1. Создайте Sandbox application keys и тестового продавца в eBay Developer Portal.
2. Получите ссылку согласия: `GET /api/v1/marketplace/ebay/consent-url`, пройдите авторизацию тестовым продавцом.
3. Обменяйте authorization code на refresh token (`EbayTokenProvider.exchange_authorization_code`) и задайте `EBAY_SANDBOX_REFRESH_TOKEN`.
4. Включите Business Policies (`AccountApi.ensure_business_policies`), создайте fulfillment/payment/return policies и inventory location в Sandbox.

## Гарантии безопасности

- Допускаются только HTTPS-хосты `*.sandbox.ebay.com` (`assert_sandbox_url` вызывается для каждого запроса, включая токены).
- При `EBAY_ENV != sandbox` адаптер не создаётся, а эндпоинты возвращают `PRODUCTION_HOST_BLOCKED` (403). Production-ключи и хост не используются.
- Без ключей или refresh token публикация возвращает `CONNECTION_REQUIRED` (HTTP 409 в API). Экспорт не подменяет публикацию, mock не подставляется.
- Публикация считается подтверждённой только при `confirmed_via_readback=true` (`listingId`, GET offer, GET inventory item/group, сверка `imageUrls`, цены, валюты и количества).
- ePID применяется только через `apply_confirmed_epid(..., confirmed_by_user=True)`; неподтверждённый ePID блокирует readiness и не уходит в payload.

## Статусы публикации

| Ситуация | Результат |
| --- | --- |
| Read-back совпал | `PUBLISHED`, `confirmed_via_readback=true` |
| Таймаут или 5xx на `publishOffer` | `UNCONFIRMED` / `PUBLISH_UNCONFIRMED`; повтор с тем же `idempotency_key` находит существующие offers, не публикует дважды и подтверждает read-back |
| Расхождение read-back | `UNCONFIRMED` / `READBACK_MISMATCH` |
| Часть SKU отклонена | `FAILED` / `PARTIAL_SUCCESS`, `partial=true`, детали в `sku_results`; группа не публикуется |
| Fingerprint или версия карточки устарели | `FAILED` / `FINGERPRINT_CONFLICT` или `VERSION_CONFLICT`; записей в eBay нет |
| Недоступный или истёкший медиа-URL | `MEDIA_REJECTED` или `READINESS_FAILED` (`MEDIA_URL_EXPIRED`, `MEDIA_URL_EXPIRING`, `MEDIA_URL_UNREACHABLE`) |

## Ограничения Sandbox и допущения

Реальные запросы к eBay Sandbox в рамках этого этапа **не выполнялись**: тесты используют `respx` и stateful-имитацию (`backend/tests/unit/stage7/fake_ebay.py`). Следующее нужно проверить вручную на реальном Sandbox.

- **Sell Feed / Seller Hub:** загрузка feed-файла через Seller Hub в Sandbox недоступна (`SELLER_HUB_UPLOAD_AVAILABLE_IN_SANDBOX = False`). Реализованы только создание task и чтение статуса; список LMS feed types в `feed.py` нужно сверить с актуальной документацией.
- **Listing GraphQL API:** отдельный lifecycle, без исполняемых мутаций. Он не смешивается с Inventory API.
- **Inventory Mapping API (`EBAY_US`), `Notification API`, AI-assisted listing previews:** не реализованы, нужен отдельный этап. Для `Notification API` на текущем этапе подтверждение идёт только через polling (`get_publication`).
- **Catalog API:** поддерживает `EBAY_AU`, `EBAY_CA` (en), `EBAY_DE`, `EBAY_ES`, `EBAY_FR`, `EBAY_GB`, `EBAY_IT`, `EBAY_US`. На остальных площадках шаг пропускается без ошибки (`skipped=true`). Данные каталога в Sandbox скудны, поиск часто возвращает пустой список.
- **Metadata API:** регуляторные endpoints (EPR, regional compliance, product safety) могут отвечать 403/404/501. Адаптер помечает их `available=false`, а не падает. Точные пути и поведение нужно проверить на Sandbox.
- **Taxonomy:** категории и aspects в Sandbox — урезанное зеркало production. Обязательные aspects могут отличаться от боевых.
- **Media API:** базовый хост `apim.sandbox.ebay.com`, версия `v1_beta`. Поведение `createImageFromUrl` и срок хранения EPS нужно подтвердить. Сверка `imageUrls` при read-back ожидает, что eBay вернёт те же EPS-URL.
- **Rate limits:** значения по умолчанию (10 вызовов в секунду, 5000 в сутки) — консервативная настройка, не официальные лимиты. Актуальные call limits нужно задать через конфигурацию.
- **SKU и заголовки:** регулярное выражение SKU (`A-Z a-z 0-9 - _`, до 50 символов) и заголовок до 80 символов — локальные правила readiness, а не гарантия принятия eBay.
- **Sandbox ≠ production:** публикации в Sandbox не создают реальных листингов, модерация и политики эмулируются неполно. Успешный прогон не гарантирует результат в production.

## Рекомендации по mock

- `MockMarketplaceAdapter` и `FakeEbay` применяются **только в тестах**. Runtime не подменяет отсутствующее подключение mock-ом.
- Для unit-тестов бизнес-логики используйте `MockMarketplaceAdapter(scenario=...)`: `ok`, `timeout`, `partial`, `readback_mismatch`, `api_error`.
- Для проверки HTTP-слоя используйте `respx` и `tests/unit/stage7/fake_ebay.py`. Точки отказа задаются через `fail_item_skus`, `fail_offer_skus`, `publish_error`, `publish_status`, `drop_images_on_readback`, `overrides`.
- Интеграционные прогоны с реальным Sandbox держите отдельно (маркер, ручной запуск). CI не должен зависеть от Sandbox-ключей.
- Лимитер принимает `clock` и `sleeper`: используйте детерминированные часы, чтобы не ждать окна в тестах.

## Запуск тестов

```bash
cd backend
.venv/bin/python -m pytest tests/unit/stage7 -q
```
