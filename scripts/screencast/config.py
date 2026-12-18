"""Константы и пути демо-скринкаста: стенд, файлы для загрузки, окно записи."""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUTPUT_MP4 = ROOT / "docs" / "assets" / "demo.mp4"
BASE_URL = "http://localhost:5173"
API_URL = "http://localhost:8000"
DEMO_FILES_DIR = Path("/Users/slavakulikov/Desktop/mpa/товары для демо/дл скрнкст")
# Загрузка из списка дашборда: предпочтительно показываем её на стр. 5 (среди 50
# последних). Если она уже уехала за окно, сценарий берёт первую «Готово к проверке».
TARGET_ADMIN_JOB = "422d2a2c-cd92-4c86-a857-b042d8fc75b0"

VIEWPORT = {"width": 1280, "height": 800}
