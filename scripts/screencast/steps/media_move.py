"""Перенос медиа: селектор «Фото для переноса»."""

from __future__ import annotations


class MediaMoveSteps:
    """Перенос медиа: селектор «Фото для переноса»."""

    def open_media_move(self) -> None:
        """Открывает селектор «Фото для переноса», показывает список фото и закрывает.

        Страницу, пока открыт список, не прокручиваем (раньше скролл уходил под
        открытым списком — после `Escape` экран «прыгал»); после закрытия тоже
        ничего не прокручиваем — переход к следующему шагу остаётся на месте.
        """
        page = self.page
        rec = self.rec
        rec.pause(0.4)
        select = page.get_by_label("Фото для переноса").first
        rec.scroll_to(select, align=0.45)
        rec.pause(0.25)
        rec.click(select, pause_after=0.7)
        page.keyboard.press("Escape")
        rec.pause(0.45)
