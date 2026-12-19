"""Прокрутка собственных скролл-контейнеров (панели, модалки, превью)."""

from __future__ import annotations

from playwright.sync_api import Locator  # pyright: ignore[reportMissingImports]

from .protocol import TypedMixin
from .window_scroll import scroll_duration


class ContainerScrollMixin(TypedMixin):
    """Плавная rAF-прокрутка скролл-контейнера и подвод элемента внутри него."""

    def _smooth_container_scroll(self, container: Locator, delta: float, duration: float | None = None) -> None:
        """Плавно прокручивает скролл-контейнер на `delta` px rAF-анимацией (равномерно)."""
        if abs(delta) < 0.5:
            return
        if duration is None:
            duration = scroll_duration(delta)
        container.evaluate(
            """(el, [delta, duration]) => new Promise((resolve) => {
                const start = el.scrollTop;
                const t0 = performance.now();
                const step = (now) => {
                    const k = Math.min(1, (now - t0) / (duration * 1000));
                    el.scrollTop = start + delta * k;
                    if (k < 1) requestAnimationFrame(step); else resolve(null);
                };
                requestAnimationFrame(step);
            })""",
            [delta, duration],
        )

    def _container_metrics(self, container: Locator) -> dict[str, float]:
        """scrollTop/высота видимой части/полная высота скролл-контейнера."""
        return container.evaluate("(el) => ({top: el.scrollTop, height: el.clientHeight, scroll: el.scrollHeight})")

    def scroll_container_to_bottom(self, container: Locator, keep_cursor: bool = False) -> None:
        """Прокручивает собственный скролл-контейнер (панель, модалку) до конца.

        `keep_cursor=True` — не переводить курсор в центр контейнера (оставить его там,
        где он стоит, например на фоне модалки слева от предпросмотра).
        """
        if not keep_cursor:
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

    def scroll_container_to_center(self, container: Locator, element: Locator) -> None:
        """Плавно прокручивает скролл-контейнер, ставя `element` по центру его окна."""
        box = container.bounding_box()
        el_box = element.bounding_box()
        if box is None or el_box is None:
            raise RuntimeError("Элемент или контейнер не видны")
        delta = (el_box["y"] + el_box["height"] / 2) - (box["y"] + box["height"] / 2)
        if abs(delta) > 4:
            self._smooth_container_scroll(container, delta)
        self.pause(0.15)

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
            self.pause(0.15)
            after = container.evaluate("(el) => el.scrollTop")
            if abs(after - before) < 1:
                break
        self.pause(0.3)
        box = container.bounding_box()
        if box is not None:
            self.move_to(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)

    def _move_over(self, container: Locator) -> None:
        """Плавно ставит курсор в центр контейнера, чтобы прокрутка относилась именно к нему.

        Именно `move_to`, а не мгновенный `page.mouse.move`: мгновенный перенос — это
        телепорт курсора на экране (и `self.pos` рассинхронизируется с оверлеем).
        """
        box = container.bounding_box()
        if box is None:
            raise RuntimeError("Контейнер не виден")
        self.move_to(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
