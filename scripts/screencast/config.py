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
# Загрузка, которую показываем в деталях дашборда (как в исходном ролике): лежит на
# 15-й странице списка при сортировке «Дата создания» по возрастанию (см. `dashboard_flow`).
TARGET_ADMIN_JOB = "3fd5ce8d-1a80-42fa-bafc-3555ad5f6c90"

VIEWPORT = {"width": 1280, "height": 800}
# Стартовая позиция курсора в первом кадре: пустая зона правой колонки под панелью
# «Недавние загрузки» (не на кнопках и не на дропзоне).
INITIAL_CURSOR = {"x": 890, "y": 630}
