#!/bin/sh
# Идемпотентная первичная настройка локального WordPress + WooCommerce для DEV-окружения.
set -eu

PUBLIC_URL="${WOOCOMMERCE_PUBLIC_URL:-http://localhost:8081}"
ADMIN_PASSWORD="${WOOCOMMERCE_ADMIN_PASSWORD:-admin}"
CURRENCY="${WOOCOMMERCE_CURRENCY:-RUB}"
CREDS_FILE="/run/woocommerce/credentials.json"

echo "[woocommerce-setup] Ожидание готовности БД..."
i=0
until wp db check --allow-root >/dev/null 2>&1 || wp db check >/dev/null 2>&1; do
  i=$((i + 1))
  if [ "$i" -ge 30 ]; then
    echo "[woocommerce-setup] БД не ответила за отведённое время." >&2
    exit 1
  fi
  sleep 2
done

if ! wp core is-installed >/dev/null 2>&1; then
  echo "[woocommerce-setup] Установка WordPress ($PUBLIC_URL)..."
  wp core install \
    --url="$PUBLIC_URL" \
    --title="MP AutoListing Shop" \
    --admin_user=admin \
    --admin_password="$ADMIN_PASSWORD" \
    --admin_email=admin@example.com \
    --skip-email
fi

# При смене WOOCOMMERCE_PUBLIC_URL синхронизируем home и siteurl
wp option update home "$PUBLIC_URL" >/dev/null
wp option update siteurl "$PUBLIC_URL" >/dev/null
wp option update blogname "MP AutoListing Shop" >/dev/null

if ! wp plugin is-installed woocommerce >/dev/null 2>&1; then
  echo "[woocommerce-setup] Установка плагина WooCommerce..."
  # Линейка 10.8 поддерживает WordPress 6.9; latest уже требует WordPress 7.0.
  wp plugin install woocommerce --version=10.8.0 --activate
else
  wp plugin activate woocommerce >/dev/null 2>&1 || true
fi

if ! wp theme is-installed storefront >/dev/null 2>&1; then
  echo "[woocommerce-setup] Установка темы Storefront..."
  wp theme install storefront --activate || true
else
  wp theme activate storefront >/dev/null 2>&1 || true
fi

wp option update woocommerce_currency "$CURRENCY" >/dev/null
wp option update woocommerce_coming_soon no >/dev/null
wp option update woocommerce_store_pages_only no >/dev/null
wp rewrite structure '/%postname%/' --hard >/dev/null 2>&1 || true

mkdir -p /run/woocommerce
if [ ! -s "$CREDS_FILE" ]; then
  echo "[woocommerce-setup] Создание Application Password для REST API..."
  # Удаляем возможные старые пароли с тем же именем, чтобы не плодить дубликаты
  EXISTING_UUID="$(wp user application-password list admin --format=json | tr ',' '\n' | grep -B1 '"name":"autolisting"' | head -n1 | sed 's/.*"uuid":"\([^"]*\)".*/\1/' || true)"
  if [ -n "$EXISTING_UUID" ]; then
    wp user application-password delete admin "$EXISTING_UUID" >/dev/null 2>&1 || true
  fi
  PASS="$(wp user application-password create admin autolisting --porcelain)"
  printf '{"username":"admin","app_password":"%s"}\n' "$PASS" > "$CREDS_FILE"
  chmod 644 "$CREDS_FILE"
fi

echo "[woocommerce-setup] Готово: $PUBLIC_URL"
