# WooCommerce: магазин для публикации

Документ описывает интеграцию `WooCommerceAdapter` (`backend/app/marketplace/woocommerce/`) с локальным WordPress + WooCommerce в Docker Compose.

## Как устроена DEV-инфраструктура

При запуске `make dev` вместе со стеком поднимаются три сервиса (только в [`environments/docker/dev/docker-compose.yml`](../environments/docker/dev/docker-compose.yml)):

| Сервис | Назначение | Порт / том |
| --- | --- | --- |
| `woocommerce-db` | MariaDB 11 для WordPress/WooCommerce | том `woocommerce_db` |
| `woocommerce` | WordPress 6 + PHP 8.3 + Apache | `http://localhost:8081` (`WOOCOMMERCE_PORT`), том `woocommerce_html` |
| `woocommerce-setup` | Одноразовая инициализация WP-CLI (`deploy/woocommerce/setup.sh`) | том `woocommerce_secrets` (`/run/woocommerce/credentials.json`) |

При первом запуске `woocommerce-setup` автоматически:
1. Устанавливает WordPress (`Shop`) и включает тему Storefront.
2. Устанавливает и активирует плагин **WooCommerce 10.8.0** (совместим с WordPress 6.9), выставляет валюту (`WOOCOMMERCE_CURRENCY`, по умолчанию `RUB`), отключает экран «Coming soon» и включает красивые URL (`/%postname%/`).
3. Генерирует **Application Password** для пользователя `admin` и сохраняет его в `/run/woocommerce/credentials.json` (том монтируется в `backend` в режиме read-only).

При повторном запуске название уже установленного магазина также обновляется до `Shop`.

- **Витрина магазина:** `http://localhost:8081`
- **Админка WordPress:** `http://localhost:8081/wp-admin/` (логин `admin`, пароль из `WOOCOMMERCE_ADMIN_PASSWORD`, по умолчанию `admin`)

## Как публикуются карточки

1. На этапе **«Проверка и размещение»** в UI проверяется `GET /api/v1/marketplace/woocommerce/status`.
2. Публикация разрешена только для карточек со статусом `APPROVED`.
3. Сервис (`backend/app/services/marketplace_publishing/`) собирает `ListingDraft` с приоритетом локали `ru → en → zh-CN`, при необходимости подбирает пересчитанную цену в `WOOCOMMERCE_CURRENCY` из `price_display.converted`, загружает фото из S3 в WordPress Media API (`POST /wp-json/wp/v2/media`) и создаёт/обновляет товар по SKU (`POST/PUT /wp-json/wc/v3/products`).
4. После создания выполняется контрольное чтение (`GET /wp-json/wc/v3/products/{id}`). Статус `PUBLISHED` ставится только при подтверждённом `read-back`.
5. В результате возвращаются `listing_id`, ссылка на витрину (`listing_url`) и ссылка в админку (`admin_url`).

## Открытие витрины с телефона (LAN)

В DEV-окружении `WP_HOME` и `WP_SITEURL` динамически подстраиваются под заголовок `Host` входящего запроса, поэтому витрина открывается и с компьютера (`http://localhost:8081`), и со смартфона в локальной сети (`http://<LAN-IP-компьютера>:8081`) без редиректа на `localhost`.

Frontend в DEV тоже слушает LAN (`0.0.0.0:5173`): с телефона откройте `http://<LAN-IP-компьютера>:5173` в той же Wi‑Fi сети (не guest/изолированный VLAN). API идёт через Vite-прокси на том же origin, отдельный CORS для LAN не нужен.

Если нужно, чтобы ссылки на опубликованные товары (`listing_url`), возвращаемые бэкендом, тоже вели на LAN-IP:
1. Задайте `WOOCOMMERCE_PUBLIC_URL=http://<LAN-IP-компьютера>:8081` в `environments/docker/dev/.env`.
2. Перезапустите стек (`make dev-restart`).

## Ограничения

- В PROD магазин поднимается через `environments/docker/prod/docker-compose.yml` с отдельными томами MariaDB и WordPress. Caddy публикует его по `https://<APP_DOMAIN>/store/`; backend обращается к нему по внутреннему адресу `http://woocommerce` и читает автоматически созданный Application Password из тома `woocommerce_secrets`.
- Перед первым запуском PROD задайте `WOOCOMMERCE_DB_PASSWORD` и `WOOCOMMERCE_ADMIN_PASSWORD` в `environments/docker/prod/.env`. Данные магазина сохраняются в томах при обычном перезапуске.
- Используется одна базовая валюта магазина (`WOOCOMMERCE_CURRENCY`, по умолчанию `RUB`).
- Категории на стороне WooCommerce автоматически не создаются — товар публикуется как `simple` со статусом `publish`, SKU, ценой, остатком, описанием, атрибутами и изображениями.
