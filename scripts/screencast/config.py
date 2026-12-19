"""Константы и пути демо-скринкаста: стенд, файлы для загрузки, окно записи."""

from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUTPUT_MP4 = ROOT / "docs" / "assets" / "demo.mp4"
# Стенд можно переопределить (например, на LAN-адрес DEV-фронтенда, если 127.0.0.1:5173
# занят параллельным dev-сервером другого worktree).
BASE_URL = os.environ.get("MPA_DEMO_BASE_URL", "http://localhost:5173")
API_URL = "http://localhost:8000"
DEMO_FILES_DIR = Path("/Users/slavakulikov/Desktop/mpa/товары для демо/дл скрнкст")
# Загрузка из списка дашборда: показываем именно её (как в исходном ролике). Админка
# запрашивает 50 последних загрузок, поэтому страницу с ней сценарий находит сам.
TARGET_ADMIN_JOB = "a508aac8-a3b0-468f-9982-af790fe552e9"

VIEWPORT = {"width": 1280, "height": 800}
