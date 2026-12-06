"""Маршруты просмотра, редактирования и согласования товарных карточек (Этап 5)."""

from fastapi import APIRouter

router = APIRouter(prefix="/cards", tags=["cards"])
