"""Человеческие действия Playwright: курсор, клики, ввод и прокрутка."""

from __future__ import annotations

import math

from playwright.sync_api import Locator, Page  # pyright: ignore[reportMissingImports]

from .config import VIEWPORT


class Point:
    """Координаты указателя на экране."""

    __slots__ = ("x", "y")

    def __init__(self, x: float, y: float) -> None:
        self.x = x
        self.y = y


class Recorder:
    """Ведёт курсор, клавиатуру и прокрутку так, как это делает человек."""

    def __init__(self, page: Page) -> None:
        self.page = page
        self.pos = Point(VIEWPORT["width"] * 0.5, VIEWPORT["height"] * 0.5)

    def move_to(self, x: float, y: float, duration: float = 0.18) -> None:
        """Подводит курсор с кубическим замедлением у цели (ease-out)."""
        start = self.pos
        steps = max(10, int(duration / 0.016))
        step_ms = max(12, int((duration * 1000) / steps))
        for i in range(1, steps + 1):
            t = i / steps
            eased = 1 - math.pow(1 - t, 3)
            self.page.mouse.move(
                start.x + (x - start.x) * eased,
                start.y + (y - start.y) * eased,
            )
            self.page.wait_for_timeout(step_ms)
        self.pos = Point(x, y)

    def scroll_by(self, delta: float, duration: float | None = None) -> None:
        """Плавно прокручивает окно на `delta` px rAF-анимацией (ease-out).

        Колесо Playwright шлёт дискретные шаги, а браузер применяет их рывками: в записи
        25 fps это выглядит как дёрганье (кадр с шагом, кадр без движения). Анимация через
        requestAnimationFrame обновляет позицию каждый кадр — движение ровное.
        """
        if abs(delta) < 0.5:
            return
        if duration is None:
            duration = min(0.9, max(0.18, abs(delta) / 1400.0))
        self.page.evaluate(
            """([delta, duration]) => new Promise((resolve) => {
                const start = window.scrollY;
                const t0 = performance.now();
                const ease = (k) => 1 - Math.pow(1 - k, 3);
                const step = (now) => {
                    const k = Math.min(1, (now - t0) / (duration * 1000));
                    window.scrollTo(0, start + delta * ease(k));
                    if (k < 1) requestAnimationFrame(step); else resolve(null);
                };
                requestAnimationFrame(step);
            })""",
            [delta, duration],
        )

    def _header_bottom(self) -> float:
        """Нижняя граница sticky-шапки: клик по перекрытому ею элементу попадёт в шапку."""
        box = self.page.locator(".mp-shell-header").first.bounding_box()
        return box["y"] + box["height"] if box else 0.0

    def scroll_to(
        self,
        locator: Locator,
        align: float = 0.5,
        tolerance: float = 24,
    ) -> None:
        """Плавно подводит элемент к нужной позиции в кадре при необходимости."""
        locator.wait_for(state="visible")
        self.page.wait_for_timeout(40)
        for _ in range(5):
            box = locator.bounding_box()
            if box is None:
                return
            top_limit = self._header_bottom() + 12
            if top_limit <= box["y"] and box["y"] + box["height"] <= VIEWPORT["height"] - 40:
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

    def hover(
        self,
        locator: Locator,
        duration: float = 0.18,
        settle: float = 0.12,
    ) -> Locator:
        """Плавно наводит курсор на элемент и выдерживает форму указателя."""
        self.scroll_to(locator)
        box = locator.bounding_box()
        if box is None:
            raise RuntimeError("Элемент не виден на странице")
        self.move_to(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2, duration)
        self.pause(settle)
        return locator

    def click(
        self,
        locator: Locator,
        duration: float = 0.18,
        settle: float = 0.12,
        pause_after: float = 0.18,
    ) -> None:
        """Наводит курсор, выдерживает паузу, нажимает с естественным удержанием 70 мс."""
        self.hover(locator, duration, settle)
        self.page.mouse.down()
        self.page.wait_for_timeout(70)
        self.page.mouse.up()
        if pause_after > 0:
            self.pause(pause_after)

    def type_text(
        self,
        locator: Locator,
        text: str,
        delay: float = 30,
        pause_after: float = 0.16,
    ) -> None:
        """Ставит каретку кликом, выдерживает паузу и набирает текст посимвольно."""
        self.click(locator, settle=0.12, pause_after=0.0)
        self.page.wait_for_timeout(120)
        self.page.keyboard.press("ControlOrMeta+a")
        self.page.keyboard.type(text, delay=delay)
        if pause_after > 0:
            self.pause(pause_after)

    def pause(self, seconds: float) -> None:
        """Пауза для чтения результата действия."""
        self.page.wait_for_timeout(int(seconds * 1000))

    def scroll_amount(self, delta: float, duration: float | None = None) -> None:
        """Плавно листает страницу на заданное расстояние."""
        self.scroll_by(delta, duration=duration)
        self.pause(0.10)

    def _smooth_container_scroll(self, container: Locator, delta: float, duration: float | None = None) -> None:
        """Плавно прокручивает скролл-контейнер на `delta` px rAF-анимацией (ease-out)."""
        if abs(delta) < 0.5:
            return
        if duration is None:
            duration = min(0.9, max(0.18, abs(delta) / 1400.0))
        container.evaluate(
            """(el, [delta, duration]) => new Promise((resolve) => {
                const start = el.scrollTop;
                const t0 = performance.now();
                const ease = (k) => 1 - Math.pow(1 - k, 3);
                const step = (now) => {
                    const k = Math.min(1, (now - t0) / (duration * 1000));
                    el.scrollTop = start + delta * ease(k);
                    if (k < 1) requestAnimationFrame(step); else resolve(null);
                };
                requestAnimationFrame(step);
            })""",
            [delta, duration],
        )

    def _container_metrics(self, container: Locator) -> dict[str, float]:
        """scrollTop/высота видимой части/полная высота скролл-контейнера."""
        return container.evaluate("(el) => ({top: el.scrollTop, height: el.clientHeight, scroll: el.scrollHeight})")

    def scroll_container_to_bottom(self, container: Locator) -> None:
        """Прокручивает собственный скролл-контейнер (панель, модалку) до конца."""
        self._move_over(container)
        metrics = self._container_metrics(container)
        self._smooth_container_scroll(container, metrics["scroll"] - metrics["height"] - metrics["top"])
        self.pause(0.10)

    def scroll_container_to_top(self, container: Locator) -> None:
        """Прокручивает собственный скролл-контейнер до начала."""
        self._move_over(container)
        metrics = self._container_metrics(container)
        self._smooth_container_scroll(container, -metrics["top"])
        self.pause(0.10)

    def scroll_container_to_element(self, container: Locator, element: Locator) -> None:
        """Прокручивает собственный скролл-контейнер, пока элемент не попадёт в кадр.

        Сдвиг считается по краям элемента (а не по направлению «выше/ниже» с полем допуска):
        у границы элемент мог не помещаться ни на пиксель, и колесо дёргалось туда-обратно,
        пока не кончится лимит шагов.
        """
        self._move_over(container)
        margin = 8
        for _ in range(8):
            box = container.bounding_box()
            if box is None:
                raise RuntimeError("Контейнер не виден")
            el_box = element.bounding_box()
            if el_box is None:
                break
            top = box["y"] + margin
            bottom = box["y"] + box["height"] - margin
            if top <= el_box["y"] and el_box["y"] + el_box["height"] <= bottom:
                break
            if el_box["y"] < top:
                delta = el_box["y"] - top
            else:
                delta = el_box["y"] + el_box["height"] - bottom
            before = container.evaluate("(el) => el.scrollTop")
            self._smooth_container_scroll(container, delta)
            after = container.evaluate("(el) => el.scrollTop")
            if abs(after - before) < 1:
                break
        box = container.bounding_box()
        if box is not None:
            self.page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)

    def _move_over(self, container: Locator) -> None:
        """Ставит курсор в центр контейнера, чтобы прокрутка относилась именно к нему."""
        box = container.bounding_box()
        if box is None:
            raise RuntimeError("Контейнер не виден")
        self.page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
