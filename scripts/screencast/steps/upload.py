"""Шаги загрузки каталога: выбор файлов, обработка, сводка и экспорт."""

from __future__ import annotations

from ..config import DEMO_FILES_DIR


class UploadSteps:
    """Шаги загрузки каталога: выбор файлов, обработка, сводка и экспорт."""

    def upload_catalog(self) -> None:
        """Выбирает три файла из папки для демо и отправляет их на создание карточек."""
        page = self.page
        rec = self.rec
        files = sorted(str(p) for p in DEMO_FILES_DIR.glob("*") if p.suffix.lower() in {".docx", ".pdf"})
        assert len(files) == 3, f"Ожидались 3 файла для демо, найдено {len(files)}: {files}"
        zone = page.locator(".mp-dropzone")
        rec.hover(zone)
        with page.expect_file_chooser() as chooser_info:
            rec.click(zone, settle=0.14, pause_after=0.0)
        chooser_info.value.set_files(files)
        rec.pause(0.8)
        page.get_by_text(files[0].rsplit("/", 1)[-1], exact=True).first.wait_for(timeout=10000)
        rec.pause(0.3)
        # Показать список выбранных файлов, затем нажать «Создать карточки».
        rec.click(page.get_by_role("button", name="Создать карточки"), pause_after=0.1)

    def wait_cards_and_tools(self) -> None:
        """Ждёт появления карточек после обработки (с вырезкой статичного ожидания)."""
        page = self.page
        self.wait_cut(page.get_by_text("Товары из каталога", exact=True), timeout_ms=240000)
        self.rec.pause(0.6)

    def load_quality_summary(self) -> None:
        """Нажимает «Загрузить» в блоке «Сводка по обработке»."""
        page = self.page
        rec = self.rec
        heading = page.get_by_text("Сводка по обработке", exact=True)
        rec.scroll_to(heading, align=0.35)
        rec.pause(0.3)
        rec.click(page.locator("button.mp-quality-refresh-btn"), pause_after=0.9)

    def run_export(self) -> None:
        """Нажимает «Экспортировать» в блоке «Экспорт карточек»."""
        page = self.page
        rec = self.rec
        heading = page.get_by_text("Экспорт карточек", exact=True)
        rec.scroll_to(heading, align=0.35)
        rec.pause(0.25)
        rec.click(page.get_by_role("button", name="Экспортировать", exact=True), pause_after=1.0)
