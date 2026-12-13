# Деплой и CI/CD (Production VPS)

Проект использует двухконтурный GitHub Actions пайплайн:

- **CI** ([`.github/workflows/ci.yml`](../.github/workflows/ci.yml)) — запускается на каждый PR и push в `develop` / `main`: `backend` (`ruff`, `mypy`, `pyright`, `pytest` ≥ 85%), `frontend` (`tsc`, `eslint`, `prettier`, `vitest`, `build`), `compose-config`, `clamav-smoke`, `security` (`pip-audit`, `npm audit`, `gitleaks`), `e2e` (Playwright).
- **CD** ([`.github/workflows/cd.yml`](../.github/workflows/cd.yml)) — запускается при публикации релизного тега `v*.*.*` (например, `v0.1.0`) или вручную (`workflow_dispatch`):
  1. Собирает production-образы `backend`, `frontend` и `clamav` и публикует их в GitHub Container Registry (`ghcr.io`) с тегами `sha-<short_sha>` (или `vX.Y.Z`) и `latest`.
  2. Синхронизирует `environments/docker/base/`, `environments/docker/prod/docker-compose.yml`, `Makefile`, `configs/` и `deploy/` на VPS по SSH (`rsync`).
  3. Запускает [`deploy/scripts/deploy.sh`](../deploy/scripts/deploy.sh): делает pre-deploy бэкап Postgres, скачивает образы (`pull`), перезапускает стек с профилем `vps` (Caddy + автоматический HTTPS), проверяет healthcheck ключевых сервисов и при сбое автоматически откатывается на предыдущий тег.

## 1. Первичная подготовка VPS (Ubuntu 24.04 LTS)

1. Установите Docker Engine и Docker Compose plugin:

```bash
curl -fsSL https://get.docker.com | sudo sh
```

2. Создайте выделенного пользователя `deploy`, добавьте его в группу `docker` и подготовьте каталог приложения:

```bash
sudo adduser --disabled-password --gecos "" deploy
sudo usermod -aG docker deploy
sudo mkdir -p /opt/marketplace-autolisting
sudo chown -R deploy:deploy /opt/marketplace-autolisting
```

3. Сгенерируйте SSH-ключ для GitHub Actions (без passphrase) и добавьте публичный ключ в `/home/deploy/.ssh/authorized_keys`:

```bash
ssh-keygen -t ed25519 -C "github-actions-mpa-deploy" -f ~/.ssh/mpa_deploy -N ""
```

4. Настройте DNS: A-запись для `APP_DOMAIN` (например, `mp-autolisting.slvklkv.com`) должна указывать на IP-адрес VPS. Откройте в фаерволе порты `22`, `80` и `443`.

5. Создайте на сервере `/opt/marketplace-autolisting/environments/docker/prod/.env` на основе [`environments/docker/prod/.env.example`](../environments/docker/prod/.env.example) и заполните секреты (`POSTGRES_PASSWORD`, `RABBITMQ_PASSWORD`, `S3_ACCESS_KEY`, `S3_SECRET_KEY`, `WOOCOMMERCE_DB_PASSWORD`, `WOOCOMMERCE_ADMIN_PASSWORD`, `TELEGRAM_BOT_TOKEN`, `OPENROUTER_API_KEY` и т. д.). `ADMIN_API_TOKEN` опционален: пустой — админка открыта, заданный — нужен `X-Admin-Token`. Удобнее: локально `make env-init`, заполнить `environments/docker/prod/.env`, затем `make sync-env-prod`.

## 2. Настройка GitHub Environment `production`

В настройках репозитория (**Settings → Environments → New environment → `production`**) добавьте:

### Secrets

| Имя | Обязательно | Описание |
| --- | --- | --- |
| `VPS_HOST` | Да | IP-адрес или домен VPS |
| `VPS_USER` | Да | SSH-пользователь (например, `deploy`) |
| `VPS_SSH_KEY` | Да | Приватный SSH-ключ (`~/.ssh/mpa_deploy`) |
| `VPS_PORT` | Нет | SSH-порт (по умолчанию `22`) |
| `VPS_KNOWN_HOSTS` | Нет | Результат `ssh-keyscan -H <VPS_HOST>` (если не задан, вычисляется автоматически) |

### Локальная заливка `environments/docker/prod/.env` на VPS

CD **не** доставляет `environments/docker/prod/.env`. Файл с Mac на сервер кладёт `make sync-env-prod` (прямой `rsync` по SSH).

1. Один раз: `cp environments/vps/.env.example environments/vps/.env` и заполните `VPS_HOST` (и при необходимости user/port/ключ) — те же значения, что в Environment `production`.
2. При каждом production-деплое: **сначала** запустите деплой (тег / CD), **сразу после старта**, пока идут проверки/сборка на GitHub:

```bash
make sync-env-prod
```

Так заливка env идёт параллельно с CI/CD и успевает до шага `deploy.sh` на VPS. CD compose-`rsync` файл `.env` не затирает.

### Variables

| Имя | По умолчанию | Описание |
| --- | --- | --- |
| `VPS_DEPLOY_PATH` | `/opt/marketplace-autolisting` | Путь размещения на VPS |
| `PUBLIC_APP_URL` | `https://mp-autolisting.slvklkv.com` | Публичный HTTPS URL для external smoke check |

## 3. Деплой и откат

- **Релизный деплой по тегу:** влейте `develop` в `main`, опубликуйте тег (например, `git tag v0.1.0 && git push origin v0.1.0`), сразу выполните `make sync-env-prod` — CD соберёт образы и обновит сервер; `environments/docker/prod/.env` уже на VPS с компа.
- **Ручной деплой или откат через GitHub Actions:** **Actions → CD → Run workflow**; чтобы откатиться без пересборки, укажите в поле `image_tag` нужный тег (например, `sha-102287c`).
- **Ручной откат прямо на сервере:**

```bash
cd /opt/marketplace-autolisting && ./deploy/scripts/rollback.sh
```

## 4. Профиль ClamAV и флаг `CLAMAV_ENABLED` (DEV и PROD)

Сервис `clamav` в [`environments/docker/base/docker-compose.yml`](../environments/docker/base/docker-compose.yml) вынесен в профиль `profiles: [clamav]`.

- **DEV ([`Makefile`](../Makefile)):** `COMPOSE_DEV` всегда включает `--profile clamav`, поэтому `make dev` поднимает контейнер `clamav` вместе со стеком (в [`environments/docker/dev/.env.example`](../environments/docker/dev/.env.example) по умолчанию `CLAMAV_ENABLED=true`).
- **PROD ([`deploy/scripts/deploy.sh`](../deploy/scripts/deploy.sh)):** профиль `--profile clamav` подключается автоматически только если в `environments/docker/prod/.env` задано `CLAMAV_ENABLED=true` (`1` / `yes`). При `CLAMAV_ENABLED=false` контейнер `clamav` не запускается.
- **Локальный PROD (`make prod`):** `COMPOSE_PROD` в [`Makefile`](../Makefile) запускается без `--profile clamav` (в [`environments/docker/prod/.env.example`](../environments/docker/prod/.env.example) по умолчанию `CLAMAV_ENABLED=false`); для сборки образа `make prod-build` передаёт `--profile clamav` явно.
