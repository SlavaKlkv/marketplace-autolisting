"""Шаги загрузки каталога: выбор файлов, обработка, сводка и экспорт."""

from __future__ import annotations

import time

from ..config import DEMO_FILES_DIR

# Сводка по обработке: React запрашивает её сам, как только задача становится
# терминальной; в ролике блок должен прийти с нуля по клику «Загрузить».
QUALITY_REPORT_GLOB = "**/api/v1/jobs/*/quality-report"


class UploadSteps:
    """Шаги загрузки каталога: выбор файлов, обработка, сводка и экспорт."""

    def upload_catalog(self) -> None:
        """Выбирает три файла из папки для демо и отправляет их на создание карточек."""
        page = self.page
        rec = self.rec
        files = sorted(str(p) for p in DEMO_FILES_DIR.glob("*") if p.suffix.lower() in {".docx", ".pdf"})
        assert len(files) == 3, f"Ожидались 3 файла для демо, найдено {len(files)}: {files}"
        self.expected_cards = len(files)
        if getattr(self, "_quality_route_off", False):
            page.unroute(QUALITY_REPORT_GLOB)
        # Автозагрузку сводки при терминальном статусе глушим (ошибка без показа ошибки в UI),
        # пока `load_quality_summary` не снимет перехват перед кликом «Загрузить».
        page.route(QUALITY_REPORT_GLOB, self._block_quality_report)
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

    def show_processing_progress(self) -> None:
        """Показывает статус-панели обработки целиком с верха и быстро проматывает 0→100%.

        После клика «Создать карточки» страница остаётся на месте отправки формы —
        прокручиваем её наверх, чтобы шапка прогресса («Обработка файлов»/«Создание
        карточек», процент, сводка, экспорт, инструкции) была видна целиком, и
        анимируем процент с 0 до 100, пока реальная обработка идёт в фоне. Ожидание
        карточек после анимации вырезается сразу — без застывших 100%.
        """
        page = self.page
        rec = self.rec
        # Полоса прогресса при 0% имеет нулевую ширину — Playwright считает её невидимой,
        # поэтому ждём появления в DOM (attached), а не visible.
        progress = page.get_by_role("progressbar")
        progress.first.wait_for(state="attached", timeout=60000)
        rec.scroll_to_top()
        rec.pause(0.25)
        total = self.expected_cards
        rec.fast_forward_progress(1.8, total=total)
        # Удержать кадры со 100%: анимация шкалы иначе обрывалась на ~79% перед
        # следующим этапом, и зритель не видел, что обработка файлов дошла до конца.
        rec.pause(0.4)
        # Второй этап пайплайна: «Сопоставление товаров» со спиннером (без полосы).
        rec.show_matching_stage(2.0, total=total)
        # Третий этап: «Создание карточек» — полоса прогресса и счётчик карточек.
        rec.show_card_creation_stage(2.4, total=total)
        # И этот этап доводим до 100% и держим, чтобы не срезать финал.
        rec.pause(0.4)

    def wait_cards_and_tools(self) -> None:
        """Ждёт создания всех карточек после обработки (с вырезкой статичного ожидания)."""
        page = self.page
        cards = page.locator(".mp-cards-grid .mp-surface-clickable")
        expected = self.expected_cards
        cut_start = self.now()
        page.get_by_text("Товары из каталога", exact=True).first.wait_for(state="visible", timeout=240000)
        cards.first.wait_for(state="visible", timeout=60000)
        # Список показывает карточки по мере создания: ждём все, чтобы ниже
        # прокручивать уже полную страницу.
        deadline = time.monotonic() + 240
        while cards.count() < expected and time.monotonic() < deadline:
            page.wait_for_timeout(200)
        self.rec.stop_progress()
        cut_end = self.now()
        if cut_end - cut_start > 0.25:
            self.cuts.append((cut_start, cut_end))
        self.rec.pause(0.5)

    def load_quality_summary(self) -> None:
        """Нажимает «Загрузить» в блоке «Сводка по обработке» — данные приходят с нуля."""
        page = self.page
        rec = self.rec
        heading = page.get_by_text("Сводка по обработке", exact=True)
        rec.scroll_to(heading, align=0.35)
        rec.pause(0.3)
        button = page.locator("button.mp-quality-refresh-btn")
        label = button.inner_text().strip()
        if label == "Обновить":
            raise RuntimeError("Сводка уже загружена автоматически — ждали пустой блок «Загрузить»")
        # Снимаем глушение автозагрузки: клик «Загрузить» запросит сводку у бэкенда.
        page.unroute(QUALITY_REPORT_GLOB)
        self._quality_route_off = True
        rec.click(button, pause_after=1.1)

    def _block_quality_report(self, route) -> None:
        """Отвечает ошибкой на авто-запрос сводки, пока в ролике не нажат «Загрузить»."""
        route.fulfill(status=503, content_type="application/json", body='{"detail": "deferred"}')

    def run_export(self) -> None:
        """Нажимает «Экспортировать» в блоке «Экспорт карточек»."""
        page = self.page
        rec = self.rec
        heading = page.get_by_text("Экспорт карточек", exact=True)
        rec.scroll_to(heading, align=0.35)
        rec.pause(0.25)
        rec.click(page.get_by_role("button", name="Экспортировать", exact=True), pause_after=1.0)
