#!/usr/bin/env bash
# Идемпотентный скрипт production-деплоя Marketplace AutoListing на VPS.
# Поддерживает pre-deploy бэкап БД, pull образов из registry, проверку healthcheck
# и автоматический откат на предыдущий IMAGE_TAG при сбое запуска.

set -Eeuo pipefail

# Загружает KEY=VALUE из .env без shell-интерпретации: `source` раскрывает
# `$`/`$$` (bcrypt-хэши MONITOR_BASIC_AUTH_HASH и другие секреты), поэтому
# значения экспортируются как есть.
load_env_file() {
  local file="$1" line key value
  while IFS= read -r line || [[ -n "$line" ]]; do
    line="${line%$'\r'}"
    [[ -z "$line" || "$line" == \#* ]] && continue
    [[ "$line" == *=* ]] || continue
    key="${line%%=*}"
    value="${line#*=}"
    [[ "$key" =~ ^[A-Za-z_][A-Za-z0-9_]*$ ]] || continue
    # Снимаем парные кавычки (только внешние), не трогая содержимое значения.
    if [[ ${#value} -ge 2 && "${value:0:1}" == '"' && "${value: -1}" == '"' ]]; then
      value="${value:1:${#value}-2}"
    elif [[ ${#value} -ge 2 && "${value:0:1}" == "'" && "${value: -1}" == "'" ]]; then
      value="${value:1:${#value}-2}"
    fi
    export "$key=$value"
  done < "$file"
}

DEPLOY_DIR="${DEPLOY_DIR:-$(pwd)}"
IMAGE_REGISTRY="${IMAGE_REGISTRY:-ghcr.io/slavaklkv/}"
IMAGE_TAG="${IMAGE_TAG:?IMAGE_TAG is required (e.g. sha-abcdef1 or latest)}"
HEALTH_TIMEOUT_SECONDS="${HEALTH_TIMEOUT_SECONDS:-180}"
SKIP_BACKUP="${SKIP_BACKUP:-0}"
ENABLE_AUTO_ROLLBACK="${ENABLE_AUTO_ROLLBACK:-1}"
BACKUP_KEEP_COUNT="${BACKUP_KEEP_COUNT:-10}"

cd "$DEPLOY_DIR"

ENV_PROD="$DEPLOY_DIR/environments/docker/prod/.env"
mkdir -p "$DEPLOY_DIR/environments/docker/prod"
# Одноразовая миграция со старых путей
if [[ ! -f "$ENV_PROD" && -f "$DEPLOY_DIR/environments/prod/.env" ]]; then
  mv "$DEPLOY_DIR/environments/prod/.env" "$ENV_PROD"
  echo "[deploy] migrated environments/prod/.env → environments/docker/prod/.env"
elif [[ ! -f "$ENV_PROD" && -f "$DEPLOY_DIR/.env.prod" ]]; then
  mv "$DEPLOY_DIR/.env.prod" "$ENV_PROD"
  echo "[deploy] migrated .env.prod → environments/docker/prod/.env"
fi

if [[ ! -f "$ENV_PROD" ]]; then
  echo "[deploy] ERROR: environments/docker/prod/.env not found in $DEPLOY_DIR" >&2
  exit 1
fi

export IMAGE_REGISTRY IMAGE_TAG

COMPOSE_CMD=(
  docker compose
  --project-directory "$DEPLOY_DIR"
  -p mpa-prod
  -f environments/docker/base/docker-compose.yml
  -f environments/docker/prod/docker-compose.yml
  --env-file environments/docker/prod/.env
  --profile vps
)

# Запускаем контейнер ClamAV только когда CLAMAV_ENABLED=true в environments/docker/prod/.env
CLAMAV_ENABLED_VAL="$(grep -E '^CLAMAV_ENABLED=' "$ENV_PROD" | tail -n1 | cut -d= -f2- | tr -d '[:space:]' | tr '[:upper:]' '[:lower:]' || true)"
if [[ "${CLAMAV_ENABLED_VAL:-true}" == "true" || "${CLAMAV_ENABLED_VAL:-}" == "1" || "${CLAMAV_ENABLED_VAL:-}" == "yes" ]]; then
  COMPOSE_CMD+=(--profile clamav)
else
  echo "[deploy] CLAMAV_ENABLED=${CLAMAV_ENABLED_VAL} — контейнер clamav не запускается"
fi

# Профиль monitoring (Uptime Kuma + docker-events-notify + caddy-monitor) подключаем,
# только если мониторинг уже запущен (маркер в .deploy-state или живой контейнер).
# Иначе следующий `up -d --remove-orphans` снёс бы monitoring-контейнеры как «лишние».
if [[ -f "$DEPLOY_DIR/.deploy-state/monitoring" ]] \
  || docker ps --format '{{.Names}}' 2>/dev/null | grep -q '^mpa-prod-uptime-kuma-'; then
  COMPOSE_CMD+=(--profile monitoring)
  echo "[deploy] monitoring profile enabled (мониторинг запущен ранее)"
fi

STATE_DIR="$DEPLOY_DIR/.deploy-state"
mkdir -p "$STATE_DIR"

PREV_TAG=""
if [[ -f "$STATE_DIR/current_tag" ]]; then
  PREV_TAG="$(tr -d '[:space:]' < "$STATE_DIR/current_tag")"
fi

echo "[deploy] Target image: ${IMAGE_REGISTRY}marketplace-autolisting-*:${IMAGE_TAG}"
if [[ -n "$PREV_TAG" ]]; then
  echo "[deploy] Previous image tag: ${PREV_TAG}"
fi

backup_database() {
  if [[ "$SKIP_BACKUP" == "1" ]]; then
    echo "[deploy] Skipping pre-deploy database backup (SKIP_BACKUP=1)"
    return 0
  fi

  local pg_cid
  pg_cid="$("${COMPOSE_CMD[@]}" ps -q postgres 2>/dev/null || true)"
  if [[ -z "$pg_cid" ]]; then
    echo "[deploy] Postgres container is not running yet; skipping pre-deploy backup"
    return 0
  fi

  mkdir -p "$DEPLOY_DIR/backups"
  load_env_file "$ENV_PROD"

  local ts backup_file
  ts="$(date -u +%Y%m%d_%H%M%S)"
  backup_file="$DEPLOY_DIR/backups/pre_deploy_${ts}_${IMAGE_TAG}.sql.gz"
  echo "[deploy] Creating pre-deploy DB backup: $backup_file"
  "${COMPOSE_CMD[@]}" exec -T postgres pg_dump \
    -U "${POSTGRES_USER:-postgres}" \
    "${POSTGRES_DB:-autolisting}" | gzip -9 > "$backup_file"

  # Ротация: оставляем только последние BACKUP_KEEP_COUNT бэкапов
  ls -1t "$DEPLOY_DIR/backups"/pre_deploy_*.sql.gz 2>/dev/null \
    | tail -n +"$((BACKUP_KEEP_COUNT + 1))" \
    | xargs -r rm -f
}

wait_for_healthy() {
  local service="$1"
  local deadline=$((SECONDS + HEALTH_TIMEOUT_SECONDS))
  echo "[deploy] Waiting for service '$service' to become healthy (timeout ${HEALTH_TIMEOUT_SECONDS}s)..."

  while (( SECONDS < deadline )); do
    local cid status
    cid="$("${COMPOSE_CMD[@]}" ps -q "$service" 2>/dev/null || true)"
    if [[ -n "$cid" ]]; then
      status="$(docker inspect --format '{{if .State.Health}}{{.State.Health.Status}}{{else}}{{.State.Status}}{{end}}' "$cid" 2>/dev/null || echo "unknown")"
      if [[ "$status" == "healthy" || "$status" == "running" ]]; then
        if [[ "$status" == "healthy" ]]; then
          echo "[deploy] Service '$service' is healthy."
          return 0
        fi
        # Для сервисов без healthcheck (например, caddy) достаточно статуса running
        local has_health
        has_health="$(docker inspect --format '{{if .State.Health}}yes{{else}}no{{end}}' "$cid" 2>/dev/null || echo "no")"
        if [[ "$has_health" == "no" ]]; then
          echo "[deploy] Service '$service' is running."
          return 0
        fi
      fi
      if [[ "$status" == "unhealthy" || "$status" == "exited" || "$status" == "dead" ]]; then
        echo "[deploy] ERROR: Service '$service' entered bad state: $status" >&2
        return 1
      fi
    fi
    sleep 3
  done

  echo "[deploy] ERROR: Timed out waiting for service '$service' to become healthy" >&2
  return 1
}

rollback_to_previous() {
  if [[ "$ENABLE_AUTO_ROLLBACK" != "1" ]]; then
    echo "[deploy] Auto-rollback disabled." >&2
    return 0
  fi
  if [[ -z "$PREV_TAG" || "$PREV_TAG" == "$IMAGE_TAG" ]]; then
    echo "[deploy] No distinct previous tag available for rollback." >&2
    return 0
  fi

  echo "[deploy] Rolling back to previous tag: $PREV_TAG" >&2
  IMAGE_TAG="$PREV_TAG" "${COMPOSE_CMD[@]}" pull || true
  IMAGE_TAG="$PREV_TAG" "${COMPOSE_CMD[@]}" up -d --no-build --remove-orphans || true
}

sync_s3_config() {
  load_env_file "$ENV_PROD"

  if [[ -n "${S3_ACCESS_KEY:-}" && -n "${S3_SECRET_KEY:-}" ]]; then
    mkdir -p "$DEPLOY_DIR/deploy/s3"
    cat > "$DEPLOY_DIR/deploy/s3/seaweedfs-s3.json" <<EOF
{
  "identities": [
    {
      "name": "autolisting-prod",
      "credentials": [
        {
          "accessKey": "${S3_ACCESS_KEY}",
          "secretKey": "${S3_SECRET_KEY}"
        }
      ],
      "actions": ["Admin", "Read", "Write", "List", "Tagging"]
    }
  ]
}
EOF
    chmod 600 "$DEPLOY_DIR/deploy/s3/seaweedfs-s3.json"
  fi
}

backup_database
sync_s3_config

echo "[deploy] Pulling images..."
"${COMPOSE_CMD[@]}" pull

echo "[deploy] Starting services..."
"${COMPOSE_CMD[@]}" up -d --no-build --remove-orphans
# Пересоздаём caddy и s3, чтобы bind-mount конфигов (Caddyfile, seaweedfs-s3.json)
# гарантированно подхватил новый inode после rsync/генерации.
"${COMPOSE_CMD[@]}" up -d --no-build --force-recreate --no-deps s3 caddy

if ! wait_for_healthy backend || ! wait_for_healthy frontend || ! wait_for_healthy caddy; then
  echo "[deploy] Deployment verification failed. Collecting diagnostics..." >&2
  "${COMPOSE_CMD[@]}" ps >&2 || true
  "${COMPOSE_CMD[@]}" logs --tail=80 backend frontend caddy >&2 || true
  rollback_to_previous
  exit 1
fi

if [[ -n "$PREV_TAG" && "$PREV_TAG" != "$IMAGE_TAG" ]]; then
  echo "$PREV_TAG" > "$STATE_DIR/previous_tag"
fi
echo "$IMAGE_TAG" > "$STATE_DIR/current_tag"
date -u +"%Y-%m-%dT%H:%M:%SZ" > "$STATE_DIR/last_deploy_at"

echo "[deploy] Pruning unused Docker images older than 7 days..."
docker image prune -f --filter "until=168h" >/dev/null 2>&1 || true

echo "[deploy] Deployment succeeded! Active tag: ${IMAGE_TAG}"
"${COMPOSE_CMD[@]}" ps
