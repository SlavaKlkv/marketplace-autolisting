"""Перенос медиа: селектор «Фото для переноса»."""

from __future__ import annotations


class MediaMoveSteps:
    """Перенос медиа: селектор «Фото для переноса»."""

    def open_media_move_and_scroll(self) -> None:
        """Открывает селектор «Фото для переноса», листает страницу вниз, закрывает."""
        page = self.page
        rec = self.rec
        rec.pause(0.4)
        select = page.get_by_label("Фото для переноса").first
        rec.scroll_to(select, align=0.5)
        rec.pause(0.25)
        rec.click(select, pause_after=0.5)
        rec.scroll_amount(160, step=24, wait=16)
        rec.pause(0.3)
        page.keyboard.press("Escape")
        rec.pause(0.4)
