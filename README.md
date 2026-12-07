<h1 align="center">Marketplace AutoListing</h1>

<p align="center">
  <a href="https://www.python.org/"><img src="https://img.shields.io/badge/Python-3.14-3776AB?logo=python&amp;logoColor=white" alt="Python 3.14"></a>
  <a href="https://fastapi.tiangolo.com/"><img src="https://img.shields.io/badge/FastAPI-0.115%2B-009688?logo=fastapi&amp;logoColor=white" alt="FastAPI"></a>
  <a href="https://docs.celeryq.dev/"><img src="https://img.shields.io/badge/Celery-RabbitMQ-37814A?logo=celery&amp;logoColor=white" alt="Celery + RabbitMQ"></a>
  <a href="https://www.postgresql.org/"><img src="https://img.shields.io/badge/PostgreSQL-17-4169E1?logo=postgresql&amp;logoColor=white" alt="PostgreSQL 17"></a>
  <a href="https://react.dev/"><img src="https://img.shields.io/badge/React-18-61DAFB?logo=react&amp;logoColor=black" alt="React 18"></a>
  <a href="https://www.typescriptlang.org/"><img src="https://img.shields.io/badge/TypeScript-5.6%2B-3178C6?logo=typescript&amp;logoColor=white" alt="TypeScript"></a>
  <a href="https://docs.docker.com/compose/"><img src="https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&amp;logoColor=white" alt="Docker Compose"></a>
</p>

<p align="center">
  AI-платформа для автоматизации подготовки, проверки и размещения товарных карточек на маркетплейсах на основе сообщений и загруженных файлов.
</p>

---

## Стек

| Контур | Технологии |
| --- | --- |
| **Backend и API** | Python 3.14 (`uv`), FastAPI, Pydantic v2, SQLAlchemy 2 (`asyncpg` + `psycopg`), Alembic, `aiogram 3` |
| **Фоновые очереди** | Celery (`catalog_processing`, `model_io`, Beat), RabbitMQ, Transactional Outbox, Redis |
| **Хранение и безопасность** | PostgreSQL 17, S3-совместимое хранилище (SeaweedFS в локальном контуре / AWS S3 в PROD), ClamAV |
| **Парсинг, OCR и LLM** | `ParserRegistry` (PDF / DOCX / PPTX / JPEG / PNG / TIFF / WEBP / TXT / CSV / XLSX), `PP-StructureV3` ONNX / `Docling`, `ModelProvider` / `VisionModelProvider` |
| **Frontend (Mini App + Админка)** | React 18, TypeScript, Mantine 7, TanStack Query, `i18next` (`ru` / `en` / `zh-CN`), Vite |
| **Качество и инфраструктура** | Docker Compose (`DEV` / `TEST` / `PROD` + `cloudflared` / `Caddy`), `Ruff`, `mypy`, `pyright`, `pytest-cov`, `ESLint`, `Prettier`, `Vitest`, `Playwright` |

## Структура проекта

```text
marketplace-autolisting/
├── backend/                     # FastAPI API, воркеры Celery, OutboxDispatcher, TelegramAdapter, тесты и Alembic
│   ├── app/
│   │   ├── api/                 # GET /health и версионированное API /api/v1/
│   │   ├── channels/            # InputChannel и TelegramAdapter (aiogram 3)
│   │   ├── export/              # MarketplaceListingMapping, ExportService (JSON/CSV) и checksum
│   │   ├── models/              # Базовые ORM-модели SQLAlchemy 2
│   │   ├── parsers/             # ParserRegistry и контракт SourceParser
│   │   ├── providers/           # Контракты ModelProvider, VisionModelProvider, Search и FX
│   │   ├── marketplace/         # MarketplaceAdapter, MockMarketplaceAdapter (только тесты) и eBay Sandbox (`ebay/`, см. docs/ebay-sandbox.md)
│   │   ├── schemas/             # Pydantic-схемы и доменные перечисления
│   │   └── workers/             # Celery (catalog_processing, model_io, Beat) и OutboxDispatcher
│   ├── alembic/                 # Миграции БД
│   ├── tests/                   # Unit- и API-тесты (pytest + branch coverage)
│   ├── Dockerfile               # Multi-stage: dev | test | prod
│   └── pyproject.toml           # Зависимости и настройки Ruff / mypy / pytest
├── frontend/                    # Единый SPA-каркас для Telegram Mini App и админ-панели
│   ├── src/
│   │   ├── adapters/            # Изолированный адаптер Telegram WebApp
│   │   ├── api/                 # Типизированный HTTP-клиент
│   │   ├── i18n/                # Словари интерфейса (ru, en, zh-CN)
│   │   └── pages/               # MiniAppPage и AdminPage
│   ├── e2e/                     # Сценарии Playwright
│   ├── Dockerfile               # Multi-stage: dev | test | build -> prod (Nginx)
│   └── package.json
├── configs/                     # Декларативные шаблоны CatalogProfile, ContentProfile и MarketplaceListingMapping
├── .github/workflows/ci.yml     # GitHub Actions CI
├── THIRD_PARTY_NOTICES.md       # Минимальный реестр сторонних лицензий
├── deploy/                      # Конфигурации ClamAV (clamd.conf), S3 CORS и Caddy
├── docker-compose.yml           # Базовый стек (PROD) + опциональные профили tunnel и vps
├── docker-compose.dev.yml       # Override DEV (Compose Watch + Vite HMR + uvicorn --reload)
├── docker-compose.test.yml      # Override TEST (изолированные проверки)
├── Makefile                     # Единая точка входа для окружений и проверок
└── ROADMAP.md                   # План реализации по этапам ТЗ
```

## Окружения и запуск

| Окружение | Команда | Порты и особенности |
| --- | --- | --- |
| **DEV** | `make dev` | Frontend Vite HMR (`:5173`), FastAPI (`:8000`), RabbitMQ UI (`:15672`), SeaweedFS S3 (`:9000`), Compose Watch |
| **DEV + Quick Tunnel** | `make dev-tunnel` | Всё из DEV + временный HTTPS-адрес `cloudflared` для проверки Telegram Mini App (`make tunnel-url`) |
| **TEST** | `make test` | Изолированные контейнеры без публикации портов: `ruff`, `mypy`, `pyright`, `pytest`, `eslint`, `prettier`, `tsc`, `vitest`, `build` |
| **PROD** | `make prod` | Оптимизированные образы `backend` (`:8001`) и `frontend` Nginx (`:3080`); профиль `vps` добавляет `Caddy` TLS |

Инициализация локальных `.env.dev`, `.env.test` и `.env.prod` из шаблонов:

```bash
make env-init
```

Запуск локальной разработки с автосинхронизацией кода:

```bash
make dev
```

Полный прогон проверок в изолированном TEST-контуре:

```bash
make test
```

### Когда нужен `restart` или `rebuild` в DEV

| Что изменилось | Действие |
| --- | --- |
| Исходный код `backend/app` или `frontend/src` | Ничего — Compose Watch синхронизирует и перезапускает автоматически |
| Переменные в `.env.dev` | `make dev-restart` (пересоздание контейнеров без пересборки) |
| `pyproject.toml`, `uv.lock`, `package.json`, `package-lock.json`, `Dockerfile` | `make dev-rebuild` (или автоматический `rebuild` через Watch) |

## Универсальный экспорт (Этап 6)

`ExportArtifact` (JSON + CSV) нужен для аудита и диагностики и **не заменяет** публикацию через `MarketplaceAdapter`.

- **Mapping.** `MarketplaceListingMapping` — версионируемый YAML/JSON в [`configs/marketplace_mappings/`](configs/marketplace_mappings/) (по умолчанию `default_ebay_sandbox`). Валидируется схемой, получает SHA-256 `fingerprint`; версия иммутабельна — изменение правил требует новой `version`.
- **Воспроизводимость.** Payload и артефакты не содержат времени и случайных значений, порядок карточек не влияет на результат: повторный экспорт даёт те же байты и тот же `content_sha256`, в S3 и БД ничего не дублируется (ключ `exports/<job>/<mapping>/<version>/<sha256>.<ext>`).
- **Группировка.** Карточки группируются по категории; пустая или не описанная в `category_map` категория попадает в группу `UNCLASSIFIED` (всегда последняя).
- **CSV.** UTF-8 с BOM, CRLF; ячейки, начинающиеся с `=`, `+`, `-`, `@`, табуляции или перевода строки, получают префикс `'` (защита от formula injection). В метаданных артефакта — локаль, валюта и снимки курсов (`fx_rates`).
- **API.** `POST /api/v1/exports` (`201` — новые артефакты, `200` — полностью переиспользованы), `GET /api/v1/exports?job_id=`, `GET /api/v1/exports/{id}` (метаданные), `GET /api/v1/exports/{id}/download` (временная ссылка и SHA-256 для проверки).

## CI (GitHub Actions)

Workflow [`.github/workflows/ci.yml`](.github/workflows/ci.yml) запускается на `pull_request` и `push` в `main`/`develop`:

| Job | Что проверяет |
| --- | --- |
| `backend` | `make test-backend` (`ruff`, `mypy`, `pytest --cov-fail-under=85`) + `pyright` |
| `frontend` | `make test-frontend` (`eslint`, `prettier`, `tsc`, `vitest`, `npm run build`) |
| `compose` | `make compose-config` (dev, dev+tunnel, test, prod, prod+vps) |
| `clamav` | `make clamav-smoke` (`AlertExceedsMax`, `StreamMaxLength`) |
| `security` | `pip-audit` (из `uv.lock`), `npm audit --omit=dev --audit-level=high`, `gitleaks` |
| `e2e` | `Playwright`, запускается после `frontend` (`needs: [frontend]`) |

Локально полный набор — `make test`; корпус QIXIN (15 PDF, 1 108 стр.) проверяется интеграционным тестом `backend/tests/integration/test_qixin_corpus.py`, который пропускается без `MPA_BENCHMARK_ROOT`.

Лицензии ключевых зависимостей — в [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md) (в т. ч. AGPL-замечание по `PyMuPDF`).

## Миграции и MPA Benchmark

- Миграции PostgreSQL: `make migrate-dev` (Alembic `upgrade head` в DEV). Откат локально: `cd backend && uv run alembic downgrade base`.
- Путь к пакету MPA Benchmark задаётся через `MPA_BENCHMARK_ROOT` в `.env*`. Реестр версий DEV/HOLDOUT/CHALLENGE — в Google Sheets, см. `MPA_BENCHMARK_REGISTRY_URL` в `.env*.example`.

## Материалы

- Контрольные материалы и выборки — [MPA Benchmark (Google Drive)](https://drive.google.com/drive/folders/1njRhMHS6Y5x9s7vv8d0LsEnlO1gTDSEG?usp=drive_link).
