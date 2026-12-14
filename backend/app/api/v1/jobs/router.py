"""Маршрутизатор API задач обработки ProcessingJob.

Группы маршрутов: lifecycle, progress, actions — как в `cards/routes/`.
"""

from __future__ import annotations

from fastapi import APIRouter

from app.api.v1.jobs.routes import actions, lifecycle, progress

router = APIRouter()

router.include_router(lifecycle.router)
router.include_router(progress.router)
router.include_router(actions.router)
