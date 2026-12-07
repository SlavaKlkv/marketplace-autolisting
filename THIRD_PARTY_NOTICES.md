# THIRD_PARTY_NOTICES

Минимальный реестр ключевых сторонних компонентов Marketplace AutoListing (Этап 6).
Это **не** юридическое заключение и не полный SBOM: полный список зависимостей — `backend/uv.lock` и
`frontend/package-lock.json`. Формирование SBOM и автоматическая проверка лицензий — Часть II ROADMAP.

## Ключевые компоненты

| Компонент | Назначение | Лицензия | Примечание |
| --- | --- | --- | --- |
| [FastAPI](https://github.com/fastapi/fastapi) | HTTP API | MIT | |
| [Pydantic](https://github.com/pydantic/pydantic) / pydantic-settings | Схемы и конфигурация | MIT | |
| [SQLAlchemy](https://github.com/sqlalchemy/sqlalchemy), [Alembic](https://github.com/sqlalchemy/alembic) | ORM и миграции | MIT | |
| [Celery](https://github.com/celery/celery) | Фоновые очереди | BSD-3-Clause | |
| [aiogram](https://github.com/aiogram/aiogram) | Telegram Bot API | MIT | |
| [React](https://github.com/facebook/react), [Mantine](https://github.com/mantinedev/mantine), [TanStack Query](https://github.com/TanStack/query), [i18next](https://github.com/i18next/i18next), [Vite](https://github.com/vitejs/vite) | Frontend (Mini App и админ-панель) | MIT | |
| [Playwright](https://github.com/microsoft/playwright) | E2E-тесты | Apache-2.0 | Только dev/CI |
| [PyMuPDF](https://github.com/pymupdf/PyMuPDF) | Разбор PDF | **AGPL-3.0** или коммерческая лицензия Artifex | См. ниже |
| [PaddleOCR / PP-StructureV3](https://github.com/PaddlePaddle/PaddleOCR) | OCR/layout (primary) | Apache-2.0 | Веса моделей имеют собственные условия, см. ниже |
| [Docling](https://github.com/docling-project/docling) | OCR/layout (fallback) | MIT | Веса и сопутствующие модели — отдельные условия, см. ниже |
| [ClamAV](https://www.clamav.net/) | Антивирусная проверка (отдельный контейнер) | GPL-2.0 | Используется как независимый сервис по сети (`clamd`), код проекта с ним не линкуется |
| PostgreSQL, Redis, RabbitMQ, SeaweedFS | Инфраструктура (контейнеры) | PostgreSQL License; Redis — BSD-3-Clause до 7.2, далее по лицензии образа; RabbitMQ — MPL-2.0; SeaweedFS — Apache-2.0 | Версии и условия фиксируются образами в `docker-compose.yml` |

## Требует отдельного решения до коммерческой эксплуатации

- **PyMuPDF (AGPL-3.0).** Сетевое использование AGPL-библиотеки накладывает обязательство предоставить
  исходный код пользователям сервиса. До первой коммерческой эксплуатации нужно выбрать один из вариантов:
  коммерческая лицензия Artifex, соблюдение условий AGPL либо замена на сопоставимую альтернативу.
  Для разработки, тестов и закрытого MVP-стенда используется как есть.
- **OCR-модели (Paddle / Docling).** Лицензия кода библиотеки не распространяется автоматически на веса
  моделей и датасеты: перед включением в production каждую модель проверить отдельно и добавить в реестр.
- **Облачные LLM/VLM (OpenRouter и т. д.).** Передача страниц и кропов каталогов провайдеру требует
  договорного разрешения владельца каталога (Часть II ROADMAP).
- **Данные QIXIN и MPA Benchmark** не входят в репозиторий и не распространяются вместе с кодом.

## Как обновлять

1. При добавлении зависимости с копилефт- или нестандартной лицензией (GPL/AGPL/SSPL/RSAL, «non-commercial»,
   лицензия на веса) — добавить строку в таблицу и пункт в раздел «Требует отдельного решения».
2. Данные таблицы сверять с `uv.lock` / `package-lock.json` при каждом крупном обновлении зависимостей.
