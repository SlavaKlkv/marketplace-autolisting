"""Пакет записи демо-скринкаста Marketplace AutoListing.

Состав: конфиг стенда, векторный курсор, «человеческий» Recorder, конвертация медиа,
очистка DEV-данных и сценарий демо-прогона.
"""

from .cleanup import cleanup_demo_run
from .config import (
    BASE_URL,
    DEMO_FILES_DIR,
    INITIAL_CURSOR,
    OUTPUT_MP4,
    TARGET_ADMIN_JOB,
    VIEWPORT,
)
from .cursor import build_cursor_init_script
from .media import convert_webm_to_mp4
from .recorder import Point, Recorder
from .scenario import DemoRunner

__all__ = [
    "BASE_URL",
    "DEMO_FILES_DIR",
    "INITIAL_CURSOR",
    "OUTPUT_MP4",
    "TARGET_ADMIN_JOB",
    "VIEWPORT",
    "DemoRunner",
    "Point",
    "Recorder",
    "build_cursor_init_script",
    "cleanup_demo_run",
    "convert_webm_to_mp4",
]
