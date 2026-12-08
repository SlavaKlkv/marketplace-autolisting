<div align="center">

# Marketplace AutoListing

**AI-платформа автоматической подготовки товарных карточек для маркетплейсов
из сообщений и загруженных файлов.**

[![CI](https://github.com/SlavaKlkv/marketplace-autolisting/actions/workflows/ci.yml/badge.svg)](https://github.com/SlavaKlkv/marketplace-autolisting/actions/workflows/ci.yml)
[![Python](https://img.shields.io/badge/Python-3.14-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115%2B-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![React](https://img.shields.io/badge/React-18-61DAFB?logo=react&logoColor=black)](https://react.dev/)
[![TypeScript](https://img.shields.io/badge/TypeScript-5.6%2B-3178C6?logo=typescript&logoColor=white)](https://www.typescriptlang.org/)
[![Docker](https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&logoColor=white)](https://docs.docker.com/compose/)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-17-4169E1?logo=postgresql&logoColor=white)](https://www.postgresql.org/)

</div>

---

> **принять → просканировать → разобрать → структурировать → согласовать →
> экспортировать или опубликовать.**

Канал ввода — Telegram Mini App (и HTTP API). Файлы сначала попадают в S3 quarantine
и проходят ClamAV fail-closed; в pipeline допускаются только verified `VersionId`.
Карточки версионируются (`PENDING` / `APPROVED` / `REJECTED`); публикация на eBay
не подменяется экспортом.

<p align="center">
  <img src="docs/assets/miniapp-upload.png" alt="Telegram Mini App: загрузка файлов в quarantine и согласование карточек" width="900">
</p>

<p align="center">
  <img src="docs/assets/admin-panel.png" alt="Админ-панель: диагностика задач, этапов и адресный restart" width="900">
</p>

## Ключевые инварианты

| Правило | Поведение |
| --- | --- |
| **Quarantine first** | Загрузка только в quarantine prefix; в validated — после `CLEAN` и фиксации `VersionId` / checksum |
| **ClamAV fail-closed** | `INFECTED`, `SCAN_LIMIT_EXCEEDED`, `SCAN_ERROR` блокируют допуск в pipeline |
| **AI budget** | Перед платным вызовом резервируется бюджет (`MAX_AI_BUDGET_PER_JOB`); без записи `AIUsageRecord` вызов не идёт |
| **Версии карточек** | Правка или смена курса создаёт новую версию со статусом `PENDING`; устаревший fingerprint отклоняется |
| **Export ≠ publish** | `ExportArtifact` (JSON/CSV) — аудит и диагностика; публикация только через `MarketplaceAdapter` |
| **eBay только Sandbox** | Production host и production keys блокируются; без OAuth — `CONNECTION_REQUIRED` (409), без подмены mock/export |

## Как это работает

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/pipeline-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="docs/assets/pipeline-light.svg">
  <img src="docs/assets/pipeline-light.svg" alt="Пайплайн: Mini App и API uploads → S3 Quarantine и ClamAV → Outbox/Celery (parsers, extract, content, quality) → Review → Export или eBay Sandbox; админка с X-Admin-Token">
</picture>

## Возможности

| Возможность | Как устроена |
| --- | --- |
| **Приём файлов** | Presigned PUT / multipart (≥ 100 MiB), лимиты MVP, серверная проверка MIME/сигнатуры |
| **Парсеры** | `ParserRegistry` по проверенному MIME: PDF, DOCX, PPTX, JPEG/PNG/TIFF/WEBP, TXT, CSV, XLSX |
| **Структурирование** | Товарные блоки, варианты, комплекты, `PriceObservation` только с подтверждённым scope |
| **SAFE_ENRICHMENT** | Allowlist/denylist доменов, защита от SSRF; AI-атрибуты только с маркером `AI_GENERATED` |
| **Карточки** | Локали `ru` / `en` / `zh-CN`, Field Review, массовое согласование, Live Progress (polling) |
| **Админка** | Заголовок `X-Admin-Token`; без токена в `prod` — `ADMIN_DISABLED` (403) |
| **Экспорт** | Воспроизводимый `MarketplaceListingMapping`, spreadsheet-safe CSV, checksum в S3 |
| **eBay Sandbox** | OAuth, readiness, Inventory/Media API, read-back; детали — [`docs/ebay-sandbox.md`](docs/ebay-sandbox.md) |

<br>

## OCR и VLM

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/fallback-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="docs/assets/fallback-light.svg">
  <img src="docs/assets/fallback-light.svg" alt="OCR: native → Paddle primary → Docling fallback; VLM: Super VL primary, Nano Omni только spare">
</picture>

Без `OPENROUTER_API_KEY` облачный VLM пропускается; детерминированный парсинг и OCR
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
├── backend/                 # FastAPI, Celery, Outbox, TelegramAdapter, Alembic, тесты
├── frontend/                # SPA: Mini App + админ-панель
├── configs/                 # CatalogProfile, ContentProfile, MarketplaceListingMapping
├── deploy/                  # ClamAV, S3 CORS, Caddy
├── docs/                    # eBay Sandbox notes, SVG-схемы
├── .github/workflows/ci.yml
├── docker-compose*.yml
├── Makefile
└── THIRD_PARTY_NOTICES.md
```

## Быстрый старт

```bash
make env-init
make dev
```

| Окружение | Команда | Порты |
| --- | --- | --- |
| **DEV** | `make dev` | Frontend `:5173`, API `:8000`, RabbitMQ UI `:15672`, S3 `:9000` |
| **DEV + tunnel** | `make dev-tunnel` | Именованный Cloudflare Tunnel → фиксированный HTTPS [`https://mp-autolisting.slvklkv.com`](https://mp-autolisting.slvklkv.com) (`CLOUDFLARE_TUNNEL_TOKEN` в `.env.dev`) |
| **TEST** | `make test` | Изолированный прогон без публикации портов |
| **PROD** | `make prod` | Backend `:8001`, Frontend Nginx `:3080`; профиль `vps` — Caddy TLS |

Шаблоны переменных: [`.env.example`](.env.example), [`.env.dev.example`](.env.dev.example),
[`.env.test.example`](.env.test.example), [`.env.prod.example`](.env.prod.example).

| Что изменилось | Действие в DEV |
| --- | --- |
| Код `backend/app` или `frontend/src` | Ничего — Compose Watch / HMR |
| `.env.dev` | `make dev-restart` |
| `pyproject.toml`, lock-файлы, Dockerfile | `make dev-rebuild` |

Миграции: `make migrate-dev`. Откат: `cd backend && uv run alembic downgrade base`.

## Переменные, без которых ломается сценарий

| Переменная | Если пусто / не задана |
| --- | --- |
| `ADMIN_API_TOKEN` | В `prod` админка отключена (`403 ADMIN_DISABLED`); в DEV допускается `dev-admin` |
| `TELEGRAM_BOT_TOKEN` | Нет polling/webhook-бота; SPA по `http://localhost:5173` всё равно открывается в браузере |
| `TELEGRAM_WEBAPP_URL` / `PUBLIC_APP_URL` | Без HTTPS к фронту кнопка Mini App в Telegram отклоняется. В DEV: `https://mp-autolisting.slvklkv.com` + тот же origin в `CORS_ORIGINS`, затем `make dev-tunnel` |
| `CLOUDFLARE_TUNNEL_TOKEN` | `make dev-tunnel` не стартует; нужен токен туннеля `mp-autolisting` |
| `OPENROUTER_API_KEY` | Облачный VLM не вызывается |
| `EBAY_SANDBOX_*` + refresh token | Публикация → `CONNECTION_REQUIRED`; export остаётся доступен |
| `QIXIN_CORPUS_ROOT` | Интеграционный корпус QIXIN пропускается |
| `MPA_BENCHMARK_ROOT` | Материалы пакета Benchmark недоступны агентам/скриптам по каноническому корню |
| `CLAMAV_ENABLED=false` | Только для отладки; в PROD сканирование должно быть включено |

Полный список — в [`.env.example`](.env.example).

## API (обзор)

Базовый префикс: `/api/v1`. Проверка живости: `GET /health` (без секретов).

| Область | Эндпоинты |
| --- | --- |
| **Meta** | `GET /meta` |
| **Jobs** | `POST /jobs`, `GET /jobs/{id}`, `PATCH …/instructions`, `GET …/progress`, `GET …/quality-report` |
| **Uploads** | `POST /uploads/sessions`, `POST /uploads/complete` |
| **Cards** | список, версии, локали, media, review, regenerate, field-reviews, clarifications |
| **Exports** | `POST /exports`, `GET /exports`, `GET /exports/{id}`, `GET …/download` |
| **Admin** | `/admin/jobs…` (+ restart) — заголовок `X-Admin-Token` |
| **eBay** | `/marketplace/ebay/{status,consent-url,readiness,publish,publications}` |

## Экспорт

- Mapping: версионируемый YAML/JSON в [`configs/marketplace_mappings/`](configs/marketplace_mappings/).
- Повторный экспорт с тем же fingerprint не дублирует объект в S3 (`content_sha256` в ключе).
- CSV: UTF-8 BOM, CRLF, защита от formula injection (`'` перед `=`, `+`, `-`, `@`).

## CI

Workflow [`.github/workflows/ci.yml`](.github/workflows/ci.yml) на `pull_request` и `push` в `main`/`develop`:

| Job | Проверки |
| --- | --- |
| `backend` | `make test-backend` + pyright |
| `frontend` | `make test-frontend` |
| `compose` | `make compose-config` (dev / tunnel / test / prod / vps) |
| `clamav` | `make clamav-smoke` |
| `security` | `pip-audit`, `npm audit`, `gitleaks` |
| `e2e` | Playwright после `frontend` |

Локально: `make test`. Лицензии ключевых зависимостей — [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md)
(в т. ч. замечание по AGPL `PyMuPDF`).

## Материалы

Контрольные выборки OCR/VLM — [MPA Benchmark (Google Drive)](https://drive.google.com/drive/folders/1njRhMHS6Y5x9s7vv8d0LsEnlO1gTDSEG?usp=drive_link).
Корень пакета — `MPA_BENCHMARK_ROOT`; корпус QIXIN для кода/тестов — `QIXIN_CORPUS_ROOT`;
реестр версий — `MPA_BENCHMARK_REGISTRY_URL`.
