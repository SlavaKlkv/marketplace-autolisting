.PHONY: help \
	env-init compose-config sync-env-prod \
	dev dev-tunnel dev-tunnel-rebuild tunnel-url dev-down dev-logs dev-restart dev-rebuild dev-ps dev-clean \
	test test-backend test-frontend lint lint-host lint-host-backend lint-host-frontend clamav-smoke check \
	migrate-dev migration-dev migrate-prod \
	prod prod-build prod-down prod-restart prod-logs prod-ps prod-clean backup-db \
	monitor-up monitor-down monitor-ps monitor-logs

# --- Compose: environments/docker/{base,dev,test,prod} ---
COMPOSE_PROJECT_DIR = --project-directory .
COMPOSE_BASE = environments/docker/base/docker-compose.yml
COMPOSE_DEV  = docker compose $(COMPOSE_PROJECT_DIR) -p mpa-dev  -f $(COMPOSE_BASE) -f environments/docker/dev/docker-compose.yml  --env-file environments/docker/dev/.env --profile clamav
COMPOSE_TEST = docker compose $(COMPOSE_PROJECT_DIR) -p mpa-test -f $(COMPOSE_BASE) -f environments/docker/test/docker-compose.yml --env-file environments/docker/test/.env
COMPOSE_PROD = docker compose $(COMPOSE_PROJECT_DIR) -p mpa-prod -f $(COMPOSE_BASE) -f environments/docker/prod/docker-compose.yml --env-file environments/docker/prod/.env

# Параметры SSH на VPS для `sync-env-prod` (environments/vps/.env, gitignored; либо export в shell).
-include environments/vps/.env
VPS_USER ?= deploy
VPS_PORT ?= 22
VPS_SSH_KEY ?= $(HOME)/.ssh/mpa_deploy
VPS_DEPLOY_PATH ?= /opt/marketplace-autolisting

# Сообщение для make migration-dev MSG="описание"
MSG ?= auto

help: ## Показать список доступных команд
	@awk 'BEGIN {FS = ":.*## "} /^[a-zA-Z0-9_-]+:.*## / {printf "  \033[36m%-18s\033[0m %s\n", $$1, $$2}' $(MAKEFILE_LIST)

env-init: ## Создать host + docker/{dev,test,prod} .env из example (существующие не затирает)
	@test -f environments/host/.env || cp environments/host/.env.example environments/host/.env
	@test -f environments/docker/dev/.env  || cp environments/docker/dev/.env.example environments/docker/dev/.env
	@test -f environments/docker/test/.env || cp environments/docker/test/.env.example environments/docker/test/.env
	@test -f environments/docker/prod/.env || cp environments/docker/prod/.env.example environments/docker/prod/.env
	@echo "Готово: environments/host/.env и environments/docker/{dev,test,prod}/.env"

sync-env-prod: ## Залить environments/docker/prod/.env на VPS по SSH (параллельно с CI/CD после старта деплоя)
	@test -f environments/docker/prod/.env || { echo "ERROR: environments/docker/prod/.env не найден (сначала make env-init и заполните секреты)"; exit 1; }
	@test -n "$(VPS_HOST)" || { echo "ERROR: задайте VPS_HOST в environments/vps/.env или окружении (см. environments/vps/.env.example)"; exit 1; }
	@test -f "$(VPS_SSH_KEY)" || { echo "ERROR: SSH-ключ не найден: $(VPS_SSH_KEY)"; exit 1; }
	@command -v rsync >/dev/null || { echo "ERROR: нужен rsync"; exit 1; }
	@SSH_OPTS="-i $(VPS_SSH_KEY) -p $(VPS_PORT) -o StrictHostKeyChecking=accept-new"; \
	  ssh $$SSH_OPTS "$(VPS_USER)@$(VPS_HOST)" "mkdir -p '$(VPS_DEPLOY_PATH)/environments/docker/prod'"; \
	  rsync -az -e "ssh $$SSH_OPTS" \
	    environments/docker/prod/.env \
	    "$(VPS_USER)@$(VPS_HOST):$(VPS_DEPLOY_PATH)/environments/docker/prod/.env"
	@echo "Залито: environments/docker/prod/.env → $(VPS_USER)@$(VPS_HOST):$(VPS_DEPLOY_PATH)/environments/docker/prod/.env"

compose-config: ## Проверить слияние compose-конфигов для DEV / TEST / PROD / vps
	@test -f environments/docker/dev/.env || $(MAKE) env-init
	$(COMPOSE_DEV) config --quiet
	$(COMPOSE_DEV) --profile tunnel config --quiet
	$(COMPOSE_DEV) --profile quick-tunnel config --quiet
	$(COMPOSE_TEST) config --quiet
	$(COMPOSE_PROD) config --quiet
	$(COMPOSE_PROD) --profile vps config --quiet
	$(COMPOSE_PROD) --profile vps --profile monitoring config --quiet
	@echo "compose config: OK (dev, tunnel, quick-tunnel, test, prod, prod+vps)"

# ─── DEV ─────────────────────────────────────────────────────────────────────

dev: ## Локальный DEV-стек (браузер http://localhost:5173; без туннеля и Mini App)
	@test -f environments/docker/dev/.env || $(MAKE) env-init
	$(COMPOSE_DEV) up --build --watch

dev-tunnel: ## Локальный DEV-стек с постоянным Cloudflare-туннелем (нужен CLOUDFLARE_TUNNEL_TOKEN)
	@test -f environments/docker/dev/.env || $(MAKE) env-init
	$(COMPOSE_DEV) --profile tunnel up --build --watch

dev-tunnel-rebuild: ## Пересобрать DEV-образы и перезапустить с постоянным Cloudflare-туннелем
	@test -f environments/docker/dev/.env || $(MAKE) env-init
	$(COMPOSE_DEV) --profile tunnel up -d --build --force-recreate

tunnel-url: ## HTTPS-адрес после деплоя (PROD / VPS), не для локальной отладки
	@set -a && . ./environments/docker/prod/.env 2>/dev/null; set +a; \
	  echo "$${PUBLIC_APP_URL:-https://mp-autolisting.slvklkv.com}"

dev-down: ## Остановить DEV-стек (данные БД и S3 сохраняются)
	$(COMPOSE_DEV) --profile tunnel --profile quick-tunnel down

dev-logs: ## Логи DEV-сервисов
	$(COMPOSE_DEV) logs -f --tail=100

dev-restart: ## Пересоздать DEV-контейнеры без пересборки (после правки environments/docker/dev/.env)
	$(COMPOSE_DEV) up -d --force-recreate --no-build

dev-rebuild: ## Пересобрать DEV-образы и перезапустить с Watch
	$(COMPOSE_DEV) up --build --force-recreate --watch

dev-ps: ## Статус DEV-контейнеров
	$(COMPOSE_DEV) ps

dev-clean: ## Удалить DEV-контейнеры, сеть и все volumes
	$(COMPOSE_DEV) --profile tunnel --profile quick-tunnel down -v --remove-orphans

# ─── TEST ────────────────────────────────────────────────────────────────────

test: ## Все проверки в Docker (backend + frontend)
	@test -f environments/docker/test/.env || $(MAKE) env-init
	$(COMPOSE_TEST) run --rm --build backend
	$(COMPOSE_TEST) run --rm --build frontend
	$(COMPOSE_TEST) down -v --remove-orphans

test-backend: ## Проверки только backend в Docker (BACKEND_CHECK_MODE=all|lint|types|test)
	@test -f environments/docker/test/.env || $(MAKE) env-init
	$(COMPOSE_TEST) run --rm --build backend
	$(COMPOSE_TEST) down -v --remove-orphans

test-frontend: ## Проверки только frontend в Docker (FRONTEND_CHECK_MODE=all|lint|types|test|build)
	@test -f environments/docker/test/.env || $(MAKE) env-init
	$(COMPOSE_TEST) run --rm --build frontend
	$(COMPOSE_TEST) down -v --remove-orphans

lint: ## Линтеры, форматирование и проверка типов в Docker (канон)
	@test -f environments/docker/test/.env || $(MAKE) env-init
	BACKEND_CHECK_MODE=lint $(COMPOSE_TEST) run --rm --build backend
	BACKEND_CHECK_MODE=types $(COMPOSE_TEST) run --rm backend
	FRONTEND_CHECK_MODE=lint $(COMPOSE_TEST) run --rm --build frontend
	FRONTEND_CHECK_MODE=types $(COMPOSE_TEST) run --rm frontend
	$(COMPOSE_TEST) down -v --remove-orphans

lint-host-backend: ## Линт/типы backend на хосте (uv: ruff, mypy, pyright)
	cd backend && uv sync --frozen --extra dev
	cd backend && uv run ruff check app tests alembic
	cd backend && uv run ruff format --check app tests alembic
	cd backend && uv run mypy app tests alembic
	cd backend && uv run pyright --project pyrightconfig.json --pythonpath .venv/bin/python

lint-host-frontend: ## Линт/типы frontend на хосте (eslint, prettier, tsc)
	cd frontend && npm ci
	cd frontend && npm run lint
	cd frontend && npm run format:check
	cd frontend && npm run typecheck

lint-host: lint-host-backend lint-host-frontend ## Быстрый линт на хосте (параллельный путь к make lint)

clamav-smoke: ## Проверить сборку и конфигурацию clamd.conf (AlertExceedsMax, StreamMaxLength, MaxFiles) в образе ClamAV
	$(COMPOSE_TEST) --profile clamav build clamav
	$(COMPOSE_TEST) --profile clamav run --rm --entrypoint clamconf clamav -n | grep -E "AlertExceedsMax|StreamMaxLength|MaxFileSize|MaxScanSize|MaxFiles"
	$(COMPOSE_TEST) --profile clamav down -v --remove-orphans

check: test ## Алиас: полный прогон TEST-окружения

# ─── Миграции ────────────────────────────────────────────────────────────────

migrate-dev: ## Применить миграции Alembic в DEV
	$(COMPOSE_DEV) exec backend alembic upgrade head

migration-dev: ## Создать миграцию в DEV (MSG="описание")
	$(COMPOSE_DEV) exec backend alembic revision --autogenerate -m "$(MSG)"

migrate-prod: ## Применить миграции Alembic в PROD
	$(COMPOSE_PROD) exec backend alembic upgrade head

# ─── PROD ────────────────────────────────────────────────────────────────────

prod: ## Запустить PROD-стек локально
	@test -f environments/docker/prod/.env || $(MAKE) env-init
	$(COMPOSE_PROD) up -d --build

prod-build: ## Собрать production-образы backend, frontend и clamav без запуска
	@test -f environments/docker/prod/.env || $(MAKE) env-init
	$(COMPOSE_PROD) --profile clamav build backend frontend clamav

prod-down: ## Остановить PROD-стек (volumes сохраняются)
	$(COMPOSE_PROD) down

prod-restart: ## Пересоздать PROD-контейнеры без пересборки
	$(COMPOSE_PROD) up -d --force-recreate --no-build

prod-logs: ## Логи PROD-сервисов
	$(COMPOSE_PROD) logs -f --tail=100

prod-ps: ## Статус PROD-контейнеров
	$(COMPOSE_PROD) ps

prod-clean: ## Удалить PROD-контейнеры, сеть и volumes
	$(COMPOSE_PROD) down -v --remove-orphans

backup-db: ## Создать SQL-дамп PROD-БД в backups/
	@mkdir -p backups
	@set -a && [ -f environments/docker/prod/.env ] && . ./environments/docker/prod/.env; set +a; \
	FILE="backups/autolisting_$$(date +%Y%m%d_%H%M%S).sql"; \
	$(COMPOSE_PROD) exec -T postgres pg_dump -U "$${POSTGRES_USER:-postgres}" "$${POSTGRES_DB:-autolisting}" > "$$FILE"; \
	echo "Бэкап сохранён: $$FILE"


# ─── MONITORING (PROD VPS; профиль monitoring) ───────────────────────────────

monitor-up: ## Поднять мониторинг на PROD/VPS (Uptime Kuma + docker-events-notify + caddy-monitor)
	@test -f environments/docker/prod/.env || $(MAKE) env-init
	@test -n "$$(grep -E '^MONITOR_BASIC_AUTH_HASH=.+' environments/docker/prod/.env || true)" || { echo "ERROR: задайте MONITOR_BASIC_AUTH_HASH в environments/docker/prod/.env (docker run --rm caddy:2-alpine caddy hash-password --plaintext пароль)"; exit 1; }
	$(COMPOSE_PROD) --profile monitoring up -d --no-build uptime-kuma caddy-monitor docker-events-notify
	@mkdir -p .deploy-state && touch .deploy-state/monitoring
	@echo "Мониторинг поднят; UI: ssh -L 8443:127.0.0.1:8443 $(VPS_USER)@$(VPS_HOST) → http://127.0.0.1:8443"

monitor-down: ## Остановить сервисы мониторинга (volumes с историей сохраняются)
	$(COMPOSE_PROD) --profile monitoring stop uptime-kuma caddy-monitor docker-events-notify
	@rm -f .deploy-state/monitoring

monitor-ps: ## Статус контейнеров мониторинга
	$(COMPOSE_PROD) --profile monitoring ps uptime-kuma caddy-monitor docker-events-notify

monitor-logs: ## Логи мониторинга
	$(COMPOSE_PROD) --profile monitoring logs -f --tail=100 uptime-kuma caddy-monitor docker-events-notify

