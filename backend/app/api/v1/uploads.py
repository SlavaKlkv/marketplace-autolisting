"""Маршруты прямой загрузки файлов в S3 quarantine и подтверждения сессий (Этап 2)."""

from fastapi import APIRouter

router = APIRouter(prefix="/uploads", tags=["uploads"])
