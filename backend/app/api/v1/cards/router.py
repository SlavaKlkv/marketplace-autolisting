"""Маршрутизатор API карточек.

Группы OpenAPI совпадают с модулями в `routes/`:
core, review, media, fx, bulk, clarifications.
"""

from __future__ import annotations

from fastapi import APIRouter

from app.api.v1.cards.routes import bulk, clarifications, core, fx, media, review

# Префикс `/cards` задаётся на модульных роутерах (иначе `GET ""` нельзя
# подключить через `include_router`).
router = APIRouter()

# Статические сегменты (`/clarifications`, `/fx-rates`, …) — до `/{card_id}`,
# иначе UUID-валидация даёт 422. Порядок секций в Swagger — в OPENAPI_TAGS.
router.include_router(bulk.router)
router.include_router(clarifications.router)
router.include_router(fx.router)
router.include_router(review.router)
router.include_router(media.router)
router.include_router(core.router)

OPENAPI_TAGS: list[dict[str, str]] = [
    {
        "name": "cards",
        "description": "Просмотр, редактирование, версии и локали карточек",
    },
    {
        "name": "cards · review",
        "description": "Согласование карточек и решения по кандидатам полей",
    },
    {
        "name": "cards · media",
        "description": "Медиафайлы карточки и превью источников",
    },
    {
        "name": "cards · fx",
        "description": "Курсы валют и FX-снимок задачи",
    },
    {
        "name": "cards · bulk",
        "description": "Пакетные правки Preview→Diff→Apply и pre-flight аудит",
    },
    {
        "name": "cards · clarifications",
        "description": "Уточнения пользователю по карточкам",
    },
]
