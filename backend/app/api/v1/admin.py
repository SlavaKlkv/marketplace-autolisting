"""Маршруты внутренней административной панели диагностики обработки (Этап 5)."""

from fastapi import APIRouter

router = APIRouter(prefix="/admin", tags=["admin"])
