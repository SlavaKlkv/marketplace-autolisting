"""Прокрутка окна: плавный rAF-скролл и подвод элемента в кадр."""

from __future__ import annotations

from playwright.sync_api import Locator  # pyright: ignore[reportMissingImports]

from ..config import VIEWPORT
from .protocol import TypedMixin

# Скорость плавной прокрутки, px/с: спокойнее прежних 560 — длинные контейнерные
# скроллы (поля версии, предпросмотр источника, панель дашборда) успевают прочитаться.
SCROLL_SPEED = 380.0
SCROLL_MIN_DURATION = 0.28
SCROLL_MAX_DURATION = 4.0


def scroll_duration(delta: float) -> float:
    """Длительность прокрутки по расстоянию: дальше — дольше, но не бесконечно."""
    return min(SCROLL_MAX_DURATION, max(SCROLL_MIN_DURATION, abs(delta) / SCROLL_SPEED))


class WindowScrollMixin(TypedMixin):
    """Прокрутка страницы (окна) с учётом sticky-шапки и нижней панели."""

    @staticmethod
    def _scroll_duration(delta: float) -> float:
        """Длительность прокрутки по расстоянию (совместимость с прежним API)."""
        return scroll_duration(delta)

    def scroll_by(self, delta: float, duration: float | None = None) -> None:
        """Плавно прокручивает окно на `delta` px rAF-анимацией с равномерной скоростью.

        Скорость постоянная на всём пути (без разгона и торможения): движение читается
        спокойнее, чем ease-out, который в начале «вылетает», а в конце почти стоит.
        Колесо Playwright шлёт дискретные шаги, а браузер применяет их рывками: в записи
        25 fps это выглядит как дёрганье (кадр с шагом, кадр без движения). Анимация через
        requestAnimationFrame обновляет позицию каждый кадр — движение ровное.
        """
        if abs(delta) < 0.5:
            return
        if duration is None:
            duration = scroll_duration(delta)
        self.page.evaluate(
            """([delta, duration]) => new Promise((resolve) => {
                const start = window.scrollY;
                const t0 = performance.now();
                const step = (now) => {
                    const k = Math.min(1, (now - t0) / (duration * 1000));
                    window.scrollTo(0, start + delta * k);
                    if (k < 1) requestAnimationFrame(step); else resolve(null);
                };
                requestAnimationFrame(step);
            })""",
            [delta, duration],
        )

    def scroll_to_top(self) -> None:
        """Плавно прокручивает страницу к самому верху (до scrollY = 0)."""
        current = self.page.evaluate("() => window.scrollY")
        if current > 4:
            self.scroll_by(-current)
            self.page.wait_for_timeout(80)

    def scroll_amount(self, delta: float, duration: float | None = None) -> None:
        """Плавно листает страницу на заданное расстояние."""
        self.scroll_by(delta, duration=duration)
        self.pause(0.10)

    def _header_bottom(self) -> float:
        """Нижняя граница sticky-шапки: клик по перекрытому ею элементу попадёт в шапку."""
        box = self.page.locator(".mp-shell-header").first.bounding_box()
        return box["y"] + box["height"] if box else 0.0

    def _center_is_free(self, locator: Locator) -> bool:
        """Проверяет, что центр элемента не накрыт sticky-шапкой или нижней панелью."""
        return bool(
            locator.evaluate(
                """(el) => {
                    const r = el.getBoundingClientRect();
                    const x = r.left + r.width / 2;
                    const y = r.top + r.height / 2;
                    if (x < 0 || y < 0 || x > innerWidth || y > innerHeight) return false;
                    const hit = document.elementFromPoint(x, y);
                    if (!hit) return false;
                    if (hit === el || el.contains(hit)) return true;
                    return hit !== document.body && hit !== document.documentElement && hit.contains(el);
                }"""
            )
        )

    def scroll_to(
        self,
        locator: Locator,
        align: float = 0.5,
        tolerance: float = 24,
    ) -> None:
        """Плавно подводит элемент к нужной позиции в кадре при необходимости.

        Если элемент уже целиком виден в окне (и его центр не перекрыт sticky-панелью
        или шапкой), прокрутка не делается: клик по кнопкам нижней панели («Отклонить»,
        «Одобрить карточку», стрелки) не должен утаскивать страницу вниз.
        """
        locator.wait_for(state="visible")
        self.page.wait_for_timeout(40)
        for _ in range(5):
            box = locator.bounding_box()
            if box is None:
                return
            top_limit = self._header_bottom() + 12
            if (
                top_limit <= box["y"]
                and box["y"] + box["height"] <= VIEWPORT["height"]
                and self._center_is_free(locator)
            ):
                return
            delta = box["y"] + box["height"] / 2 - VIEWPORT["height"] * align
            if abs(delta) <= tolerance:
                return
            info = self.page.evaluate(
                "() => ({y: window.scrollY,"
                " max: Math.max(0, document.documentElement.scrollHeight - window.innerHeight)})"
            )
            reach = min(max(info["y"] + delta, 0.0), info["max"]) - info["y"]
            if abs(reach) <= tolerance:
                return
            self.scroll_by(reach)
            self.page.wait_for_timeout(100)
