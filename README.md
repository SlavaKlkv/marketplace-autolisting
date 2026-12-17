<div align="center">

# Marketplace AutoListing

**AI-платформа для подготовки и авторазмещения товарных карточек для маркетплейсов
из сообщений и файлов в Telegram-чате и Mini App.**

[![CI](https://github.com/SlavaKlkv/marketplace-autolisting/actions/workflows/ci.yml/badge.svg)](https://github.com/SlavaKlkv/marketplace-autolisting/actions/workflows/ci.yml)
[![Python](https://img.shields.io/badge/Python-3.14-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115%2B-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![React](https://img.shields.io/badge/React-18-61DAFB?logo=react&logoColor=black)](https://react.dev/)
[![TypeScript](https://img.shields.io/badge/TypeScript-5.6%2B-3178C6?logo=typescript&logoColor=white)](https://www.typescriptlang.org/)
[![Docker](https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&logoColor=white)](https://docs.docker.com/compose/)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-17-4169E1?logo=postgresql&logoColor=white)](https://www.postgresql.org/)
[![License: AGPL v3](https://img.shields.io/badge/License-AGPL%20v3-blue.svg)](LICENSE)

</div>

---

> **принять → просканировать → разобрать → структурировать → согласовать →
> экспортировать или опубликовать.**

Основной канал ввода — **чат Telegram-бота**: текст, файлы до 20 МиБ, ответы на уточнения
и действия по карточкам прямо в переписке. Telegram Mini App и REST API остаются доступны
(большие файлы, полный review). Файлы сначала попадают в S3 quarantine и проходят ClamAV
fail-closed; в pipeline допускаются только verified `VersionId`. Карточки версионируются
(`PENDING` / `APPROVED` / `REJECTED`); публикация в магазин не подменяется экспортом.

<p align="center">
  <a href="https://t.me/mp_autolisting_bot"><strong>@mp_autolisting_bot</strong></a>
</p>

<p align="center">
  <img src="docs/assets/preview-card.png" alt="MP AutoListing: карточка ноутбука с фото, названием, ценой и описанием" width="320" style="vertical-align: top">
  <img src="docs/assets/preview-dashboard.png" alt="MP AutoListing: дашборд — детали загрузки и покрытие качества" width="320" style="vertical-align: top">
</p>

## Ключевые инварианты

| Правило | Поведение |
| --- | --- |
| **Quarantine first** | Загрузка только в quarantine prefix; в validated — после `CLEAN` и фиксации `VersionId` / checksum |
| **ClamAV fail-closed** | `INFECTED`, `SCAN_LIMIT_EXCEEDED`, `SCAN_ERROR` блокируют допуск в pipeline |
| **AI budget** | Перед платным вызовом резервируется бюджет (`MAX_AI_BUDGET_PER_JOB`); без записи `AIUsageRecord` вызов не идёт |
| **Версии карточек** | Правка или смена курса создаёт новую версию со статусом `PENDING`; устаревший fingerprint отклоняется |
| **Export ≠ publish** | `ExportArtifact` (JSON/CSV) — аудит и диагностика; публикация только через `MarketplaceAdapter` |
| **WooCommerce** | Без внешней регистрации и платежей; без кредов — `CONNECTION_REQUIRED` (409), без подмены mock/export |

## Как это работает

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/pipeline-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="docs/assets/pipeline-light.svg">
  <img src="docs/assets/pipeline-light.svg" alt="Пайплайн: Mini App и API uploads → S3 Quarantine и ClamAV → Outbox/Celery (parsers, extract, content, quality) → Review → Export или WooCommerce; админка с X-Admin-Token">
</picture>

## Демо

Полный демо-скринкаст — [`docs/assets/demo.mp4`](docs/assets/demo.mp4) (≈2.5 мин, 1280×800): переключение тем и языка интерфейса, загрузка трёх файлов каталога, сводка и экспорт, локали карточки и превью фото, обновление курсов и рубли, регенерация названия и правка описания, одобрение/отклонение карточек, история версий с применением редактируемых полей, предпросмотр источника, перенос фото, публикация в локальный WooCommerce и разбор загрузки в дашборде (диагностика, пайплайн, «Открыть в мастере»).

Ролик воспроизводится скриптом [`scripts/record_demo.py`](scripts/record_demo.py) по живому DEV-стенду; механика и пайплайн записи — в [`scripts/README.md`](scripts/README.md).

## Возможности

| Возможность | Как устроена |
| --- | --- |
| **Приём файлов** | Presigned PUT / multipart (≥ 100 MiB), лимиты MVP, серверная проверка MIME/сигнатуры |
| **Парсеры** | `ParserRegistry` по проверенному MIME: PDF, DOCX, PPTX, JPEG/PNG/TIFF/WEBP, TXT, CSV, XLSX |
| **Структурирование** | Товарные блоки, варианты, комплекты, `PriceObservation` только с подтверждённым scope; авто-слияние ракурсов одного товара |
| **SAFE_ENRICHMENT** | Allowlist/denylist доменов, защита от SSRF; AI-атрибуты только с маркером `AI_GENERATED` |
| **Telegram-чат** | Текст и файлы → job, уточнения цены/артикула и product_listing, статус в хвосте чата, карточки с фото и кнопками (детали — ниже) |
| **Карточки** | Локали `ru` / `en` / `zh-CN`, Field Review, массовое согласование, Live Progress (polling) |
| **Админка** | Опциональный `X-Admin-Token`; без `ADMIN_API_TOKEN` доступ открыт (включая `prod`) |
| **Экспорт** | Воспроизводимый `MarketplaceListingMapping`, spreadsheet-safe CSV, checksum в S3 |
| **WooCommerce** | Магазин в DEV и PROD, загрузка фото в WordPress Media, upsert по SKU, read-back; детали — [`docs/woocommerce.md`](docs/woocommerce.md) |

<br>

## Telegram-бот: чат как основной сценарий

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/telegram-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="docs/assets/telegram-light.svg">
  <img src="docs/assets/telegram-light.svg" alt="Сценарий чата: текст/файл/подпись → разбор намерения → уточнения цены или артикула → Quarantine и ClamAV → pipeline со статусом в хвосте → уточнения с фото и кнопками → карточки с действиями, экспортом и кнопкой в магазин">
</picture>

Бот работает в режиме polling (`app.channels.telegram_bot`) и понимает четыре вида входа:

| Вход в чат | Что делает бот |
| --- | --- |
| **Текст товара** | `classify_text` отличает товар от шума и правки; текст уходит в quarantine как `chat_message.txt` и обрабатывается общим pipeline |
| **Файл / фото** | Скачивает через Bot API (до 20 МиБ, `telegram_bot_download_limit_mib`), кладёт в quarantine, подпись разбирает как поля или уточнение |
| **Голое число / сомнительная подпись** | Спрашивает «цена / артикул / не учитывать» или «это описание товара?» с inline-кнопками; ответ применяется к карточке |
| **Команды и реплай-кнопки** | `/start` — как начать, `/help` — описание и команды, `/new`, `/status`, `/cancel`; нижняя клавиатура «Новая задача» / «Статус» |

| Поведение в переписке | Механика |
| --- | --- |
| **Явные поля** | «цена 23000», «SKU …», «артикул …» в сообщении или подписи сохраняются в `chat_field_hints` и применяются к карточке без лишнего вопроса |
| **Уточнения pipeline** | Открытые `UserClarification` (media / product_merge) приходят в чат с фото из S3 и кнопками; ответ (`pcq:{token}:{idx}`) продолжает обработку и повторный finalize |
| **Статус всегда в хвосте** | Пока задача идёт, статус-сообщение редактируется; перед уточнением/ack старое удаляется и шлётся заново, чтобы оставаться последним |
| **Готовые карточки** | Приходят с главным фото и кнопками: «Одобрить / Отклонить», «Править» (название, цена, описание, свободный текст), «К списку» с пагинацией, «Экспорт» (JSON/CSV файлами) и «В магазин» для `APPROVED` |
| **Файл больше лимита** | Бот отвечает кнопкой Web App «Загрузить файлы» на тот же `job_id` (`view=upload`), задача продолжается в Mini App |
| **Mini App — опция** | Menu button «App» (ставится при старте и на `/start`) и кнопки «Открыть карточку» / «Открыть задачу» в превью |

Код: [`backend/app/channels/telegram/`](backend/app/channels/telegram/) (handlers, messaging, keyboards),
[`chat_intent.py`](backend/app/channels/chat_intent.py), [`chat_field_hints.py`](backend/app/channels/chat_field_hints.py),
[`telegram_pipeline_clarify.py`](backend/app/channels/telegram_pipeline_clarify.py).

## OCR и VLM

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/fallback-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="docs/assets/fallback-light.svg">
  <img src="docs/assets/fallback-light.svg" alt="OCR: native → Paddle primary → Docling fallback; VLM: Gemini API primary → OpenRouter / Lite fallback → auto-free; openrouter/free — последним">
</picture>

Без `GEMINI_API_KEY` и `OPENROUTER_API_KEY` облачный VLM пропускается; детерминированный парсинг и OCR
продолжают работать. Без `TELEGRAM_BOT_TOKEN` канал Telegram не поднимается — остаётся HTTP API.

## Стек

| Контур | Технологии |
| --- | --- |
| **Backend** | Python 3.14 (`uv`), FastAPI, Pydantic v2, SQLAlchemy 2, Alembic, `aiogram` 3 |
| **Очереди** | Celery (`catalog_processing`, `model_io`, Beat), RabbitMQ, Transactional Outbox, Redis |
| **Хранение** | PostgreSQL 17, S3 (SeaweedFS локально / AWS S3 в PROD), ClamAV |
| **Frontend** | React 18, TypeScript, Mantine 7, TanStack Query, `i18next`, Vite |
| **Качество** | Ruff, mypy, pyright, pytest-cov (≥ 85% branch), ESLint, Prettier, Vitest, Playwright |

## Структура

```text
marketplace-autolisting/
├── backend/                 # FastAPI, Celery, Outbox, Telegram-бот (aiogram) и Mini App API, Alembic, тесты
├── frontend/                # SPA: Mini App + админ-панель
├── configs/                 # CatalogProfile, ContentProfile, MarketplaceListingMapping
├── deploy/                  # ClamAV, S3 CORS, Caddy, WooCommerce setup, скрипты деплоя
├── environments/            # host/ + docker/{base,dev,test,prod}/ + vps/
├── docs/                    # Документация (деплой, WooCommerce), SVG-схемы и скриншоты
├── scripts/                 # Запись демо-скринкаста (Playwright) — см. scripts/README.md
├── .github/workflows/       # CI (тесты, security, E2E) и CD (ghcr.io + VPS deploy)
├── Makefile
├── LICENSE
└── THIRD_PARTY_NOTICES.md
```

## Быстрый старт

```bash
make env-init
make dev
```

| Окружение | Команда | Описание |
| --- | --- | --- |
| **DEV** | `make dev` | Локальная разработка в браузере (Watch / HMR, без туннеля и Mini App) |
| **TEST** | `make test` | Изолированный прогон проверок без публикации портов |
| **PROD** | `make prod` | Production-стек локально; профиль `vps` — Caddy TLS + HTTPS для Mini App |

| Сервис | DEV | PROD |
| --- | --- | --- |
| **Приложение (Frontend)** | [localhost:5173](http://localhost:5173) · с телефона в LAN: `http://<LAN-IP>:5173` | [mp-autolisting.slvklkv.com](https://mp-autolisting.slvklkv.com) · [localhost:3080](http://localhost:3080) |
| **API (Swagger)** | [localhost:8000/api/v1/docs](http://localhost:8000/api/v1/docs) | [localhost:8001/api/v1/docs](http://localhost:8001/api/v1/docs) |
| **WooCommerce** | [localhost:8081](http://localhost:8081) · с телефона: `http://<LAN-IP>:8081` | — |
| **RabbitMQ UI** | [localhost:15672](http://localhost:15672) | — |
| **S3 API** | `:9000` | внутренний (`app_net`) |

Шаблоны переменных: [`environments/host/.env.example`](environments/host/.env.example) (хост),
[`environments/docker/dev/.env.example`](environments/docker/dev/.env.example),
[`environments/docker/test/.env.example`](environments/docker/test/.env.example),
[`environments/docker/prod/.env.example`](environments/docker/prod/.env.example).

| Что изменилось | Действие в DEV |
| --- | --- |
| Код `backend/app` или `frontend/src` | Ничего — Compose Watch / HMR |
| `environments/docker/dev/.env` | `make dev-restart` |
| `pyproject.toml`, lock-файлы, Dockerfile | `make dev-rebuild` |

Миграции: `make migrate-dev`. Откат: `cd backend && uv run alembic downgrade base`.

## Переменные, без которых ломается сценарий

| Переменная | Если пусто / не задана |
| --- | --- |
| `ADMIN_API_TOKEN` | Пусто — админка открыта всем; задан — нужен заголовок `X-Admin-Token` |
| `TELEGRAM_BOT_TOKEN` | Нет бота: контейнер `telegram-bot` ждёт; SPA по `http://localhost:5173` открывается в браузере. Mini App — после деплоя на HTTPS |
| `TELEGRAM_MODE` | `polling` в DEV, `disabled` — канал Telegram не поднимается; другие значения (в `prod`-примере указан `webhook`) пока запускают тот же polling |
| `TELEGRAM_WEBAPP_URL` / `PUBLIC_APP_URL` | Нужны на PROD: HTTPS origin для menu button «App» и кнопок Web App (`https://mp-autolisting.slvklkv.com`). Локально можно не задавать |
| `S3_PUBLIC_ENDPOINT_URL` | Pre-signed URL для браузера. Локально: `http://127.0.0.1:9000` (не внутренний Docker `http://s3:9000`). На PROD — публичный HTTPS endpoint S3/прокси |
| `GEMINI_API_KEY` / `OPENROUTER_API_KEY` | Без обоих ключей облачные LLM/VLM пропускаются; цепочки моделей (`VLM_MODEL_PRIORITY`, `TEXT_MODEL_PRIORITY`), уровни сложности (`standard` / `heavy`) и общие fallback-флаги (`OPENROUTER_DISCOVER_FREE`, `OPENROUTER_AUTO_FREE_FALLBACK`) описаны в [`docs/llm-routing.md`](docs/llm-routing.md) |
| `WOOCOMMERCE_*` | В DEV поднимается автоматически через `woocommerce-setup`; без кредов публикация → `CONNECTION_REQUIRED`, export остаётся доступен |
| `QIXIN_CORPUS_ROOT` | Интеграционный корпус QIXIN пропускается |
| `MPA_BENCHMARK_ROOT` | Материалы пакета Benchmark недоступны агентам/скриптам по каноническому корню |
| `CLAMAV_ENABLED=false` | Только для отладки; в PROD сканирование должно быть включено |

Полный список — в [`environments/host/.env.example`](environments/host/.env.example).

## API (обзор)

Базовый префикс: `/api/v1`. Проверка живости: `GET /health` (без секретов).

| Область | Эндпоинты |
| --- | --- |
| **Meta** | `GET /meta` |
| **Jobs** | `POST /jobs`, `GET /jobs/{id}`, `PATCH …/instructions`, `POST …/confirm-uploads`, `POST …/ai-decision`, `POST …/skip-file-retries`, `POST …/pause`, `POST …/resume`, `POST …/stop`, `POST …/cancel`, `GET …/progress`, `GET …/quality-report` |
| **Uploads** | `POST /uploads/sessions`, `POST /uploads/complete` |
| **Cards** | список, версии, локали, media, review, bulk preview/apply, preflight, fx-rates, readiness, regenerate, field-reviews, clarifications |
| **Exports** | `POST /exports`, `GET /exports`, `GET /exports/{id}`, `GET …/download` |
| **Admin** | `/admin/jobs…` (+ restart) — заголовок `X-Admin-Token` |
| **WooCommerce** | `/marketplace/woocommerce/{status,jobs/{id}/publications,cards/…}` |

## Экспорт

- Mapping: версионируемый YAML/JSON в [`configs/marketplace_mappings/`](configs/marketplace_mappings/).
- Повторный экспорт с тем же fingerprint не дублирует объект в S3 (`content_sha256` в ключе).
- CSV: UTF-8 BOM, CRLF, защита от formula injection (`'` перед `=`, `+`, `-`, `@`).

## CI / CD

Workflow [`.github/workflows/ci.yml`](.github/workflows/ci.yml) на `pull_request` и `push` в `main`/`develop`:

| Job | Проверки |
| --- | --- |
| `backend` | `make test-backend` (ruff, mypy, pyright app/alembic, pytest) + полный pyright на хосте |
| `frontend` | `make test-frontend` |
| `compose` | `make compose-config` (dev / test / prod / prod+vps) |
| `clamav` | `make clamav-smoke` |
| `security` | `pip-audit`, `npm audit`, `gitleaks` |
| `e2e` | Playwright после `frontend` |

Workflow [`.github/workflows/cd.yml`](.github/workflows/cd.yml) при `push` в `main`, по тегу `v*.*.*` или вручную (`workflow_dispatch`) собирает production-образы в `ghcr.io`, синхронизирует конфиги на VPS и выполняет деплой с pre-deploy бэкапом БД и автооткатом; подробности — [`docs/deployment.md`](docs/deployment.md).

Локально: `make test` (канон в Docker) или быстрый `make lint` / `make lint-host`. Лицензия проекта — [`AGPL-3.0`](LICENSE); реестр сторонних компонентов и ограничений — [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md).

## Материалы

Контрольные выборки OCR/VLM — [MPA Benchmark (Google Drive)](https://drive.google.com/drive/folders/1njRhMHS6Y5x9s7vv8d0LsEnlO1gTDSEG?usp=drive_link).
Корень пакета — `MPA_BENCHMARK_ROOT`; корпус QIXIN для кода/тестов — `QIXIN_CORPUS_ROOT`;
реестр версий — `MPA_BENCHMARK_REGISTRY_URL`.
