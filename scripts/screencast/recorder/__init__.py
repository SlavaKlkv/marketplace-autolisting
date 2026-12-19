"""«Человеческие» действия Playwright: тонкий фасад `Recorder` над подсистемами.

Состав (независимые подсистемы, собираются в `Recorder`):
- `cursor.py` — `Point`, движение курсора, наведение, клики, ввод, паузы;
- `window_scroll.py` — плавная прокрутка окна и подвод элемента в кадр;
- `container_scroll.py` — прокрутка собственных скролл-контейнеров;
- `select_popup.py` — выбор значения в нативном `<select>` (кастомная панель опций);
- `progress_stage.py` — этапы шапки прогресса поверх React-интерфейса.

Публичные вызовы снаружи не меняются: конструктор `Recorder(page)` и методы
`move_to`/`hover`/`click`/`type_text`/`scroll_*`/`pick_option`/`run_progress_stage`…
делегируют в миксины.
"""

from __future__ import annotations

from playwright.sync_api import Page  # pyright: ignore[reportMissingImports]

from ..config import VIEWPORT
from .container_scroll import ContainerScrollMixin
from .cursor import CursorMixin, Point
from .progress_stage import ProgressStageMixin
from .select_popup import SelectPopupMixin
from .window_scroll import (
    SCROLL_MAX_DURATION,
    SCROLL_MIN_DURATION,
    SCROLL_SPEED,
    WindowScrollMixin,
    scroll_duration,
)


class Recorder(
    CursorMixin,
    WindowScrollMixin,
    ContainerScrollMixin,
    SelectPopupMixin,
    ProgressStageMixin,
):
    """Ведёт курсор, клавиатуру и прокрутку так, как это делает человек."""

    def __init__(self, page: Page) -> None:
        self.page = page
        self.pos = Point(VIEWPORT["width"] * 0.5, VIEWPORT["height"] * 0.5)


__all__ = [
    "SCROLL_MAX_DURATION",
    "SCROLL_MIN_DURATION",
    "SCROLL_SPEED",
    "Point",
    "Recorder",
    "scroll_duration",
]
