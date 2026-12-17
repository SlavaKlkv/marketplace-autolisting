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

    def next_card_until(self, name_part: str) -> None:
        """Перелистывает стрелкой, пока в поле названия не появится нужная карточка."""
        page = self.page
        rec = self.rec
        for _ in range(4):
            title = page.locator("textarea[id^='card-title-']").first.input_value()
            if name_part.lower() in title.lower():
                return
            rec.click(page.get_by_role("button", name="Следующая карточка"), pause_after=0.7)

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
            rec._wheel_by(min(remaining, 600), step=24, wait=16)
            page.wait_for_timeout(60)
        rec.pause(0.5)

    def scroll_to_top(self) -> None:
        """Плавно возвращает прокрутку страницы к началу (колесом вверх, до нуля)."""
        page = self.page
        rec = self.rec
        for _ in range(40):
            current_y = page.evaluate("() => window.scrollY")
            if current_y <= 4:
                break
            rec._wheel_by(-current_y, step=24, wait=16)
            page.wait_for_timeout(60)
        rec.pause(0.4)

    def scroll_until_back_link_hidden(self) -> None:
        """Прокручивает вниз, пока кнопка «Назад к списку» не уедет за шапку."""
        page = self.page
        rec = self.rec
        back = page.get_by_role("button", name=re.compile(r"Назад к списку"))
        rec.scroll_to(back, align=0.2)
        rec.pause(0.2)
        header = page.locator(".mp-shell-header")
        header_bottom = header.bounding_box()["y"] + header.bounding_box()["height"]
        for _ in range(30):
            box = back.bounding_box()
            if box is None or box["y"] + box["height"] < header_bottom - 8:
                break
            rec._wheel_by(48, step=24, wait=16)
            page.wait_for_timeout(40)
        rec.pause(0.5)
