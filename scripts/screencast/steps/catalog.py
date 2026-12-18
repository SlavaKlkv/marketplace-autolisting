"""Навигация по списку карточек: открыть/перелистнуть/назад и скроллы."""

from __future__ import annotations

import re


class CatalogSteps:
    """Навигация по списку карточек: открыть/перелистнуть/назад и скроллы."""

    def ensure_in_catalog(self) -> None:
        """Гарантирует, что открыт список карточек (а не detail какой-то карточки)."""
        page = self.page
        back = page.get_by_role("button", name=re.compile(r"Назад к списку"))
        if back.count() > 0 and page.locator(".mp-card-detail").count() > 0:
            self.rec.click(back, pause_after=0.5)
        page.locator(".mp-cards-grid").first.wait_for(state="visible", timeout=15000)

    def open_card(self, name_part: str) -> None:
        """Открывает карточку по фрагменту названия из списка «Товары из каталога»."""
        page = self.page
        rec = self.rec
        self.ensure_in_catalog()
        card = page.locator(".mp-cards-grid .mp-surface-clickable", has_text=re.compile(name_part, re.I)).first
        card.wait_for(state="visible", timeout=15000)
        rec.scroll_to(card, align=0.4)
        rec.pause(0.2)
        rec.click(card, pause_after=0.5)
        page.locator(".mp-card-detail").first.wait_for(state="visible", timeout=15000)

    def next_card(self) -> None:
        """Перелистывает на следующую карточку стрелкой."""
        page = self.page
        rec = self.rec
        rec.click(page.get_by_role("button", name="Следующая карточка"), pause_after=0.7)

    def _card_title(self) -> str:
        """Текущее название открытой карточки (поле «Название»)."""
        return self.page.locator("textarea[id^='card-title-']").first.input_value()

    def _card_matches(self, name_part: str) -> bool:
        """Совпадает ли название открытой карточки с искомым фрагментом."""
        return name_part.lower() in self._card_title().lower()

    def next_card_until(self, name_part: str) -> None:
        """Перелистывает стрелками, пока не откроется карточка с нужным фрагментом названия.

        Порядок карточек в списке меняется от прогона к прогону, поэтому нужную карточку
        ищем среди соседних: сначала `Следующая карточка`, затем `Предыдущая карточка`
        (со «стола» на «ноутбук» и с «ноутбука» на «стол» без промежуточной обуви), и
        только потом — оставшуюся через круг (не больше длины списка).
        """
        page = self.page
        rec = self.rec
        if self._card_matches(name_part):
            return
        next_btn = page.get_by_role("button", name="Следующая карточка")
        prev_btn = page.get_by_role("button", name="Предыдущая карточка")
        total = self._cards_total()
        # Соседняя вперёд (обувь → ноутбук через круг, обувь → стол) и соседняя назад
        # (стол → ноутбук, ноутбук → стол) — по одному шагу в каждую сторону.
        if not next_btn.is_disabled():
            rec.click(next_btn, pause_after=0.7)
            if self._card_matches(name_part):
                return
        if not prev_btn.is_disabled():
            rec.click(prev_btn, pause_after=0.7)
            if self._card_matches(name_part):
                return
        # Оставшаяся карточка — через круг вперёд, не больше длины списка.
        for _ in range(max(total, 2)):
            if next_btn.is_disabled():
                break
            rec.click(next_btn, pause_after=0.7)
            if self._card_matches(name_part):
                return
        raise RuntimeError(f"Карточка «{name_part}» не найдена перелистыванием: {self._card_title()!r}")

    def _cards_total(self) -> int:
        """Сколько всего карточек в счётчике «N/M» нижней панели (0, если не видно)."""
        counter = self.page.locator(".mp-card-review-counter")
        if counter.count() == 0:
            return 0
        match = re.search(r"/(\d+)", counter.first.inner_text())
        return int(match.group(1)) if match else 0

    def scroll_to_bottom(self) -> None:
        """Плавно прокручивает страницу до конца."""
        page = self.page
        rec = self.rec
        for _ in range(40):
            info = page.evaluate(
                "() => ({y: window.scrollY,"
                " max: Math.max(0, document.documentElement.scrollHeight - window.innerHeight)})"
            )
            remaining = info["max"] - info["y"]
            if remaining <= 4:
                break
            rec.scroll_by(remaining)
            page.wait_for_timeout(60)
        rec.pause(0.5)

    def scroll_to_card_top(self) -> None:
        """Поднимает прокрутку ровно до верха карточки — без «Назад к списку» в кадре.

        Верх `.mp-card-detail` выставляется под sticky-шапку (как при обычном открытии
        карточки): кнопка «Назад к списку» выше карточки остаётся скрытой за шапкой,
        а страница дальше вниз не прокручивается.
        """
        page = self.page
        rec = self.rec
        info = page.evaluate(
            """() => {
                const header = document.querySelector('.mp-shell-header');
                const card = document.querySelector('.mp-card-detail');
                const headerBottom = header ? header.getBoundingClientRect().bottom : 0;
                const cardTop = card ? card.getBoundingClientRect().top + window.scrollY : 0;
                return {
                    y: window.scrollY,
                    target: Math.max(0, Math.round(cardTop - headerBottom - 8)),
                };
            }"""
        )
        delta = info["target"] - info["y"]
        if abs(delta) > 4:
            rec.scroll_by(delta)
            page.wait_for_timeout(80)
        rec.pause(0.4)

    def scroll_until_back_link_hidden(self) -> None:
        """Доскролливает вниз ровно настолько, чтобы «Назад к списку» ушла под шапку.

        Ссылку не подводим в кадр: если она уже скрыта (например, после переключения
        с карточки, прокрученной до верха карточки), прокрутка не делается вовсе.
        """
        page = self.page
        rec = self.rec
        back = page.get_by_role("button", name=re.compile(r"Назад к списку"))
        header = page.locator(".mp-shell-header")
        header_box = header.bounding_box()
        header_bottom = header_box["y"] + header_box["height"] if header_box else 0.0
        for _ in range(30):
            box = back.bounding_box() if back.count() > 0 else None
            if box is None or box["y"] + box["height"] < header_bottom - 8:
                break
            rec.scroll_by(48)
            page.wait_for_timeout(40)
        rec.pause(0.4)
