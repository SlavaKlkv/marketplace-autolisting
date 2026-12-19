"""История версий, регенерация всей карточки и предпросмотр источника."""

from __future__ import annotations

import re


class VersionsSteps:
    """История версий, регенерация всей карточки и предпросмотр источника."""

    def regenerate_all(self) -> None:
        """Нажимает «Перегенерировать текст» (всю карточку) и ждёт результата."""
        page = self.page
        rec = self.rec
        btn = page.get_by_role("button", name="Перегенерировать текст", exact=True)
        rec.scroll_to(btn, align=0.45)
        rec.pause(0.25)
        rec.click(btn, pause_after=0.1)
        notice = page.get_by_text("Поля перегенерированы", exact=True)
        self.wait_cut(notice, timeout_ms=240000)
        rec.pause(0.4)
        notice.wait_for(state="detached", timeout=10000)

    def open_history_first_version(self) -> None:
        """Открывает историю версий и раскрывает первую (самую раннюю) версию."""
        page = self.page
        rec = self.rec
        history = page.locator(".mp-versions-scroll")
        for _ in range(3):
            show_btn = page.get_by_role("button", name="Показать историю")
            if show_btn.count() > 0:
                rec.click(show_btn, pause_after=0.7)
            try:
                history.wait_for(state="visible", timeout=6000)
                break
            except Exception:
                page.wait_for_timeout(500)
        history.wait_for(state="visible", timeout=15000)
        toggles = history.locator(".mp-version-row-toggle")
        rec.click(toggles.last, pause_after=0.10)
        row = history.locator(".mp-version-item").last
        row.locator(".mp-version-details").wait_for(state="visible")
        # дождаться загрузки деталей версии (поля с diff)
        summary = row.locator(".mp-version-field-card")
        self.wait_cut(summary.first, timeout_ms=30000)
        rec.pause(0.4)

    def scroll_history_fields_and_restore(self) -> None:
        """Показывает все поля версии прокруткой, возвращается и применяет редактируемые."""
        page = self.page
        rec = self.rec
        history = page.locator(".mp-versions-scroll")
        restore = history.get_by_role("button", name="Применить редактируемые поля")
        rec.scroll_container_to_bottom(history)
        rec.pause(0.4)
        rec.scroll_container_to_element(history, restore)
        rec.pause(0.3)
        rec.click(restore, pause_after=1.1)
        rec.click(page.get_by_role("button", name="Скрыть историю"), pause_after=0.5)

    def open_source_preview(self) -> None:
        """Открывает блок «Источник», файл, листает предпросмотр до конца и закрывает."""
        page = self.page
        rec = self.rec
        source_toggle = page.get_by_role("button", name=re.compile(r"^Источник")).first
        rec.scroll_to(source_toggle, align=0.4)
        rec.pause(0.2)
        rec.click(source_toggle, pause_after=0.5)
        file_btn = page.locator("button", has_text=re.compile(r"\.docx|\.pdf", re.IGNORECASE)).first
        rec.click(file_btn, pause_after=0.8)
        dialog = page.get_by_role("dialog")
        dialog.wait_for(state="visible")
        rec.pause(0.4)
        viewport = dialog.locator(".mantine-ScrollArea-viewport").first
        # Курсор держим на чёрном фоне модалки слева от документа (левая узкая полоса
        # вьюпорта), чтобы он не ездил по изображениям/тексту при прокрутке.
        self._move_cursor_to_preview_left_gutter(dialog, viewport)
        rec.scroll_container_to_bottom(viewport, keep_cursor=True)
        rec.pause(0.4)
        rec.click(dialog.locator(".mantine-Modal-close"), pause_after=0.5)

    def _move_cursor_to_preview_left_gutter(self, dialog, viewport) -> None:
        """Ставит курсор на чёрный фон модалки слева от контента предпросмотра."""
        rec = self.rec
        box = viewport.bounding_box()
        if box is None:
            return
        # Левая полоса фона: между левым краем вьюпорта и первой строкой/картинкой.
        # У structured-документа текст начинается от левого края (padding ~16px),
        # поэтому берём полосу ~24px от левого края модалки.
        dlg_box = dialog.bounding_box()
        left = (dlg_box["x"] + 24) if dlg_box else (box["x"] + 16)
        y = box["y"] + box["height"] * 0.5
        rec.move_to(left, y, 0.22)
        rec.pause(0.15)
