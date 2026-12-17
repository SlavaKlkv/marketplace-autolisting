"""Константы и пути демо-скринкаста: стенд, файлы для загрузки, окно записи."""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUTPUT_MP4 = ROOT / "docs" / "assets" / "demo.mp4"
BASE_URL = "http://localhost:5173"
API_URL = "http://localhost:8000"
DEMO_FILES_DIR = Path("/Users/slavakulikov/Desktop/mpa/товары для демо/дл скрнкст")
TARGET_ADMIN_JOB = "a508aac8-a3b0-468f-9982-af790fe552e9"

VIEWPORT = {"width": 1280, "height": 800}
SCROLL_STEP = 24
SCROLL_WAIT_MS = 16
