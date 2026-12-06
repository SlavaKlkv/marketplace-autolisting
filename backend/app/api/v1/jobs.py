"""Маршруты управления задачами обработки `ProcessingJob` (Этап 2)."""

from fastapi import APIRouter

router = APIRouter(prefix="/jobs", tags=["jobs"])
