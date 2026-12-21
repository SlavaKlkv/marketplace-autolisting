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

CD **не** доставляет `environments/docker/prod/.env`. После старта деплоя нужно **проверить фактическое состояние** файла на сервере и при необходимости залить его `make sync-env-prod` (прямой `rsync` по SSH).

1. Один раз: `cp environments/vps/.env.example environments/vps/.env` и заполните `VPS_HOST` (и при необходимости user/port/ключ) — те же значения, что в Environment `production`.
2. При каждом production-деплое: **сначала** запустите деплой (тег / CD), **сразу после старта**, пока идут проверки/сборка на GitHub, проверьте файл на VPS и, если он отсутствует или устарел, залейте:

```bash
# подставьте значения из environments/vps/.env (VPS_USER/VPS_HOST/VPS_PORT/VPS_SSH_KEY/VPS_DEPLOY_PATH)
# есть ли файл, когда изменён, и совпадает ли хеш с локальным (без вывода секретов)
shasum -a 256 environments/docker/prod/.env
ssh -i <VPS_SSH_KEY> -p <VPS_PORT> <VPS_USER>@<VPS_HOST> \
  "stat -c '%y %s' <VPS_DEPLOY_PATH>/environments/docker/prod/.env && sha256sum <VPS_DEPLOY_PATH>/environments/docker/prod/.env"

# если файла нет или хеш не совпадает — залить
make sync-env-prod
```

Так заливка env идёт параллельно с CI/CD и успевает до шага `deploy.sh` на VPS. CD compose-`rsync` файл `.env` не затирает. В итоговом отчёте по деплою укажите: залит ли файл, каким способом и совпадает ли хеш с локальным.

### Variables

| Имя | По умолчанию | Описание |
| --- | --- | --- |
| `VPS_DEPLOY_PATH` | `/opt/marketplace-autolisting` | Путь размещения на VPS |
| `PUBLIC_APP_URL` | `https://mp-autolisting.slvklkv.com` | Публичный HTTPS URL для external smoke check |

## 3. Деплой и откат

- **Релизный деплой по тегу:** влейте `develop` в `main`, опубликуйте тег (например, `git tag v0.1.0 && git push origin v0.1.0`), сразу проверьте `environments/docker/prod/.env` на VPS и при необходимости залейте `make sync-env-prod` — CD соберёт образы и обновит сервер; `environments/docker/prod/.env` уже на VPS с компа.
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
- **Память (`mem_limit: 3g`, `memswap_limit: 4g`):** пик `clamd` на крупном PDF-каталоге (256 MiB, 500 стр.) — ~2 GiB. На маленькой Docker VM (5 GiB) без лимита контейнер `clamav` вытесняется OOM-killer'ом хоста (exit 137) и пользователь получает `SCAN_ERROR`; лимит фиксирует демону память под пик и даёт 1 GiB swap-запаса.

## 5. Мониторинг падений (профиль `monitoring`)

Профиль `monitoring` добавляет в [`environments/docker/base/docker-compose.yml`](../environments/docker/base/docker-compose.yml) три сервиса. Обычный деплой (`deploy.sh`) поднимает `vps` и, по флагу, `clamav`; профиль `monitoring` подключается к нему автоматически, если мониторинг уже запущен (маркер `.deploy-state/monitoring` или живой контейнер `mpa-prod-uptime-kuma-*`) — иначе `up --remove-orphans` снёс бы его контейнеры как лишние. Первый запуск — вручную командой ниже.

| Сервис | Назначение |
| --- | --- |
| `uptime-kuma` | HTTP/TCP-проверки доступности снаружи (`https://$APP_DOMAIN/health`, `/`, `/store/`) и внутри сети (`postgres:5432`, `rabbitmq:5672`, `s3:9000`); алерты в Telegram |
| `docker-events-notify` | Слушает Docker-события `die` / `unhealthy` / `oom` только для compose-проекта `MONITOR_COMPOSE_PROJECT` (по умолчанию `mpa-prod`) и шлёт **личное** сообщение владельцу в Telegram (тот же бот, что у проекта); одноразовые `*-init`/`*-setup` и чужие контейнеры в той же сети (например, отдельный mcp-proxy) пропускаются |
| `caddy-monitor` | Веб-UI Uptime Kuma на `127.0.0.1:8443` с Basic Auth; наружу порт не публикуется |

### Уведомления только владельцу

Алерты идут в личный чат Telegram, а не широковещательно:

- `MONITOR_TELEGRAM_CHAT_ID` — ваш `chat_id` (личный id, получить можно через `getUpdates` бота или командой в чате; хранится только в `environments/docker/prod/.env`, не в git).
- Отправка выполняется через `TELEGRAM_BOT_TOKEN` того же бота. Если нужен отдельный бот — задайте `MONITOR_TELEGRAM_BOT_TOKEN`, он имеет приоритет.
- Пустой `MONITOR_TELEGRAM_CHAT_ID` — уведомления в Telegram выключены, события только пишутся в лог контейнера.

### Включение на VPS

1. Добавьте в `environments/docker/prod/.env` (локально, затем `make sync-env-prod`):

```bash
MONITOR_TELEGRAM_CHAT_ID=<ваш личный chat_id>
MONITOR_TELEGRAM_BOT_TOKEN=
# Только события этого compose-проекта (пусто — все контейнеры хоста):
MONITOR_COMPOSE_PROJECT=mpa-prod
# Пароль-хэш для Basic Auth (обязателен, иначе caddy-monitor не стартует):
# docker run --rm caddy:2-alpine caddy hash-password --plaintext "ваш-пароль"
MONITOR_BASIC_AUTH_USER=monitor
# bcrypt-хэш содержит `$`: в .env для docker compose удвойте каждый `$` → `$$2a$$14$$...`
MONITOR_BASIC_AUTH_HASH=$$2a$$14$$...
```

2. На VPS поднимите профиль:

```bash
cd /opt/marketplace-autolisting && docker compose -p mpa-prod \
  -f environments/docker/base/docker-compose.yml \
  -f environments/docker/prod/docker-compose.yml \
  --env-file environments/docker/prod/.env --profile monitoring \
  up -d --no-build uptime-kuma caddy-monitor docker-events-notify
```

3. Откройте веб-UI через SSH-туннель (порт наружу не открыт):

```bash
ssh -L 8443:127.0.0.1:8443 deploy@mp-autolisting.slvklkv.com
# затем в браузере: http://127.0.0.1:8443  (логин MONITOR_BASIC_AUTH_USER / ваш пароль)
```

4. В UI Uptime Kuma создайте мониторы (пример): `https://$APP_DOMAIN/health` (ожидается `200` и JSON `"status":"ok"`), `https://$APP_DOMAIN/`, `https://$APP_DOMAIN/store/`, `tcp://postgres:5432`, `tcp://rabbitmq:5672`, `tcp://s3:9000`; в **Settings → Notifications** добавьте Telegram-бот (токен `TELEGRAM_BOT_TOKEN`) и укажите себе в качестве получателя. Тип уведомления `Telegram — владелец` назначьте по умолчанию.

Быстрые команды (локально):

```bash
make monitor-ps
make monitor-logs
make monitor-up
```

> Внешний монитор на `https://$APP_DOMAIN/health` — обязательная страховка: локальный Uptime Kuma и `docker-events-notify` живут на том же VPS и не смогут сообщить, если недоступен сам сервер. На проде настроен UptimeRobot (HTTP-монитор `/health`, интервал 5 мин); на бесплатном тарифе доступен только e-mail-канал, Telegram-алерты полностью покрыты локальной Uptime Kuma.
