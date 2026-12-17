"""Шаги вступления: темы оформления и язык интерфейса."""

from __future__ import annotations


class IntroSteps:
    """Шаги вступления: темы оформления и язык интерфейса."""

    def intro_themes(self) -> None:
        """Темы оформления по схеме скилла: тёмная → светлая (1.0s) → системная (0.6s)."""
        page = self.page
        rec = self.rec
        rec.pause(1.0)
        rec.click(page.get_by_role("button", name="Светлая тема"), pause_after=1.0)
        rec.click(page.get_by_role("button", name="Как в системе"), pause_after=0.6)

    def switch_ui_locale(self) -> None:
        """Язык интерфейса: EN → 中文 → RU."""
        page = self.page
        rec = self.rec
        locale_bar = page.locator(".mp-shell-locale")
        rec.click(locale_bar.get_by_text("EN", exact=True), pause_after=0.8)
        rec.click(locale_bar.get_by_text("中文", exact=True), pause_after=0.8)
        rec.click(locale_bar.get_by_text("RU", exact=True), pause_after=0.8)
