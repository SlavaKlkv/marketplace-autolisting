"""Человеческие действия Playwright: курсор, клики, ввод и прокрутка."""

from __future__ import annotations

import math

from playwright.sync_api import Locator, Page  # pyright: ignore[reportMissingImports]

from .config import SCROLL_STEP, SCROLL_WAIT_MS, VIEWPORT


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

    def _wheel_by(self, delta: float, step: int = SCROLL_STEP, wait: int = SCROLL_WAIT_MS) -> None:
        """Прокручивает окно равномерными шагами колеса."""
        direction = 1 if delta > 0 else -1
        remaining = abs(delta)
        while remaining > 0.5:
            amount = min(step, remaining)
            self.page.mouse.wheel(0, direction * amount)
            self.page.wait_for_timeout(wait)
            remaining -= amount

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
            self._wheel_by(reach)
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

    def scroll_amount(self, delta: float, step: int = SCROLL_STEP, wait: int = SCROLL_WAIT_MS) -> None:
        """Плавно листает страницу колесом на заданное расстояние."""
        self._wheel_by(delta, step=step, wait=wait)
        self.pause(0.10)

    def _container_can_scroll(self, container: Locator, direction: int) -> bool:
        """Есть ли у контейнера куда скроллиться в сторону (1 — вниз, -1 — вверх)."""
        metrics = container.evaluate("(el) => ({top: el.scrollTop, height: el.clientHeight, scroll: el.scrollHeight})")
        if direction > 0:
            return metrics["top"] + metrics["height"] < metrics["scroll"] - 1
        return metrics["top"] > 1

    def _wheel_container(self, container: Locator, delta: int, wait: int) -> bool:
        """Один шаг колеса над контейнером.

        Прокрутка применяется браузером асинхронно: фиксированной паузы может не хватить,
        и тогда цикл ошибочно решает, что контейнер упёрся в конец. Поэтому ждём, пока
        `scrollTop` реально изменится (опросом), и только потом считаем шаг неудачным.
        """
        before = container.evaluate("(el) => el.scrollTop")
        self.page.mouse.wheel(0, delta)
        polls = max(6, int(240 / max(wait, 1)))
        for _ in range(polls):
            self.page.wait_for_timeout(max(wait, 8))
            if container.evaluate("(el) => el.scrollTop") != before:
                return True
        return False

    def _wheel_container_until(
        self,
        container: Locator,
        direction: int,
        step: int,
        wait: int,
    ) -> None:
        """Листает контейнер колесом в сторону, пока он может двигаться."""
        for _ in range(400):
            if not self._container_can_scroll(container, direction):
                return
            if not self._wheel_container(container, direction * step, wait):
                return

    def scroll_container_to_bottom(self, container: Locator, step: int = 48, wait: int = 12) -> None:
        """Прокручивает собственный скролл-контейнер (панель, модалку) до конца колесом."""
        self._move_over(container)
        self._wheel_container_until(container, direction=1, step=step, wait=wait)
        self.pause(0.10)

    def scroll_container_to_element(self, container: Locator, element: Locator, step: int = 24, wait: int = 16) -> None:
        """Прокручивает собственный скролл-контейнер колесом, пока элемент не попадёт в кадр."""
        self._move_over(container)
        for _ in range(400):
            box = container.bounding_box()
            if box is None:
                raise RuntimeError("Контейнер не виден")
            el_box = element.bounding_box()
            if (
                el_box is not None
                and box["y"] + 8 <= el_box["y"]
                and el_box["y"] + el_box["height"] <= box["y"] + box["height"] - 8
            ):
                break
            direction = -1 if el_box is not None and el_box["y"] < box["y"] else 1
            if not self._container_can_scroll(container, direction):
                break
            if not self._wheel_container(container, direction * step, wait):
                break
        box = container.bounding_box()
        if box is not None:
            self.page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)

    def scroll_container_to_top(self, container: Locator, step: int = 48, wait: int = 12) -> None:
        """Прокручивает собственный скролл-контейнер до начала колесом."""
        self._move_over(container)
        self._wheel_container_until(container, direction=-1, step=step, wait=wait)
        self.pause(0.10)

    def _move_over(self, container: Locator) -> None:
        """Ставит курсор в центр контейнера, чтобы колесо прокручивало именно его."""
        box = container.bounding_box()
        if box is None:
            raise RuntimeError("Контейнер не виден")
        self.page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
