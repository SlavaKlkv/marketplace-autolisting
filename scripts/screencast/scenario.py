"""Сценарий демо-скринкаста: шаги ролика и вырезание статичных ожиданий."""

from __future__ import annotations

import re
import time

from playwright.sync_api import Locator, Page  # pyright: ignore[reportMissingImports]

from .config import DEMO_FILES_DIR, TARGET_ADMIN_JOB
from .recorder import Recorder


class DemoRunner:
    """Сценарий записи: шаги ролика и вырезание статичных ожиданий."""

    def __init__(self, page: Page, rec: Recorder, recording_started: float) -> None:
        self.page = page
        self.rec = rec
        self.recording_started = recording_started
        self.cuts: list[tuple[float, float]] = []
        self.job_id: str | None = None
        self.job_source: list[str] = []
        self.listing_ids: list[str] = []

    def now(self) -> float:
        """Секунды от старта записи (для вырезания статичных интервалов)."""
        return time.monotonic() - self.recording_started

    def step(self, title: str) -> None:
        """Печатает шаг сценария в консоль для отладки прогона."""
        print(f"[{self.now():6.1f}s] {title}", flush=True)

    def wait_cut(self, locator: Locator, state: str = "visible", timeout_ms: int = 180000) -> None:
        """Дожидается элемента, вырезая статическое ожидание (после 1.2 с показа состояния)."""
        self.rec.pause(1.2)
        cut_start = self.now()
        locator.first.wait_for(state=state, timeout=timeout_ms)
        cut_end = self.now()
        if cut_end - cut_start > 0.25:
            self.cuts.append((cut_start, cut_end))

    def wait_cut_until(self, predicate, timeout_s: float = 180.0) -> None:
        """Дожидается выполнения предиката (True), вырезая статическое ожидание."""
        self.rec.pause(2.0)
        cut_start = self.now()
        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            if predicate():
                break
            self.page.wait_for_timeout(150)
        cut_end = self.now()
        if cut_end - cut_start > 0.25:
            self.cuts.append((cut_start, cut_end))

    # --- Шаги сценария ---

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

    def card_locales(self) -> None:
        """Переключает локали карточки по очереди: RU → EN → 中文 → RU, проматывая перевод."""
        page = self.page
        rec = self.rec
        seg = page.get_by_role("radiogroup", name="Язык карточки")
        title = page.locator("textarea[id^='card-title-']").first
        before = title.input_value()
        rec.click(seg.get_by_text("EN", exact=True), pause_after=0.0)
        self.wait_cut_until(
            lambda: bool(title.input_value()) and title.input_value() != before,
            timeout_s=60,
        )
        rec.pause(0.5)
        en_title = title.input_value()
        rec.click(seg.get_by_text("中文", exact=True), pause_after=0.0)
        self.wait_cut_until(
            lambda: bool(title.input_value()) and title.input_value() != en_title,
            timeout_s=60,
        )
        rec.pause(0.5)
        rec.click(seg.get_by_text("RU", exact=True), pause_after=0.8)

    def photo_lightbox(self) -> None:
        """Открывает главное фото в превью, пролистывает все и закрывает."""
        page = self.page
        rec = self.rec
        zone = page.locator(".mp-photo-zone[data-has-media='true']")
        rec.hover(zone)
        rec.click(zone, pause_after=0.5)
        lightbox = page.locator(".mp-photo-lightbox-root")
        lightbox.wait_for(state="visible")
        next_btn = lightbox.get_by_role("button", name="Следующее фото")
        thumbs = lightbox.locator(".mp-photo-lightbox-thumbs .mp-photo-thumb").count()
        for _ in range(max(thumbs, 1)):
            rec.click(next_btn, pause_after=0.35)
        rec.pause(0.2)
        rec.click(lightbox.get_by_role("button", name="Закрыть просмотр"), pause_after=0.5)

    def refresh_fx_and_ruble(self) -> None:
        """Обновляет курсы и меняет валюту цены на рубли."""
        page = self.page
        rec = self.rec
        refresh = page.get_by_role("button", name="Обновить курсы", exact=True)
        rec.scroll_to(refresh, align=0.5)
        rec.pause(0.25)
        rec.click(refresh, pause_after=1.4)
        currency = page.get_by_label("Валюта")
        rec.click(currency, pause_after=0.25)
        currency.select_option("RUB")
        page.keyboard.press("Escape")
        rec.pause(0.6)

    def regenerate_title(self) -> None:
        """Нажимает «Перегенерировать название» и ждёт обновления."""
        page = self.page
        rec = self.rec
        btn = page.get_by_role("button", name="Перегенерировать название")
        rec.scroll_to(btn, align=0.4)
        rec.pause(0.2)
        rec.click(btn, pause_after=0.1)
        notice = page.get_by_text("Поле перегенерировано", exact=True)
        self.wait_cut(notice, timeout_ms=120000)
        rec.pause(0.3)
        notice.wait_for(state="detached", timeout=10000)

    def edit_description_and_save(self) -> None:
        """Правит описание вручную и сохраняет изменения."""
        page = self.page
        rec = self.rec
        desc = page.locator("textarea[id^='card-description-']")
        rec.scroll_to(desc, align=0.5)
        rec.pause(0.2)
        rec.click(desc, settle=0.12, pause_after=0.0)
        page.keyboard.press("ControlOrMeta+a")
        rec.pause(0.15)
        page.keyboard.type(
            "Лёгкие кроссовки для города и тренировок: перфорированный верх дышит, "
            "мягкая амортизация в подошве, фиксация на шнуровке.",
            delay=28,
        )
        rec.pause(0.3)
        rec.click(page.get_by_role("button", name="Сохранить изменения"), pause_after=1.2)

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

    def approve_card(self) -> None:
        """Нажимает «Одобрить карточку» на sticky-панели внизу."""
        page = self.page
        rec = self.rec
        rec.click(page.get_by_role("button", name="Одобрить карточку"), pause_after=1.1)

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

    def scroll_to_top(self) -> None:
        """Плавно возвращает прокрутку к началу страницы."""
        rec = self.rec
        current_y = self.page.evaluate("() => window.scrollY")
        if current_y > 10:
            rec._wheel_by(current_y, step=24, wait=16)
        rec.pause(0.4)

    def reject_card(self) -> None:
        """Нажимает «Отклонить» на текущей карточке."""
        page = self.page
        rec = self.rec
        rec.click(page.get_by_role("button", name="Отклонить", exact=True), pause_after=1.1)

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

    def regenerate_all(self) -> None:
        """Нажимает «Перегенерировать текст» (всю карточку) и ждёт результата."""
        page = self.page
        rec = self.rec
        btn = page.get_by_role("button", name="Перегенерировать текст", exact=True)
        rec.scroll_to(btn, align=0.45)
        rec.pause(0.25)
        rec.click(btn, pause_after=0.1)
        notice = page.get_by_text("Карточка перегенерирована", exact=True)
        self.wait_cut(notice, timeout_ms=120000)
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
        rec.scroll_container_to_bottom(viewport, step=80, wait=14)
        rec.pause(0.4)
        rec.click(dialog.locator(".mantine-Modal-close"), pause_after=0.5)

    def back_to_catalog(self) -> None:
        """Возвращается к списку карточек кнопкой «Назад к списку»."""
        page = self.page
        rec = self.rec
        rec.click(page.get_by_role("button", name=re.compile(r"Назад к списку")), pause_after=0.6)
        page.locator(".mp-cards-grid").first.wait_for(state="visible", timeout=15000)

    def open_other_card_and_close(self) -> None:
        """Открывает другую карточку (стол) и закрывает её."""
        self.open_card("стол")
        self.rec.pause(0.4)
        self.back_to_catalog()

    def open_media_move_and_scroll(self) -> None:
        """Открывает селектор «Фото для переноса», листает страницу вниз, закрывает."""
        page = self.page
        rec = self.rec
        self.open_card("кроссовки")
        rec.pause(0.4)
        select = page.get_by_label("Фото для переноса").first
        rec.scroll_to(select, align=0.5)
        rec.pause(0.25)
        rec.click(select, pause_after=0.5)
        rec.scroll_amount(160, step=24, wait=16)
        rec.pause(0.3)
        page.keyboard.press("Escape")
        rec.pause(0.4)
        self.back_to_catalog()

    def check_readiness_and_publish(self) -> None:
        """Проверяет готовность, публикует в WooCommerce и открывает товар в магазине."""
        page = self.page
        rec = self.rec
        check_btn = page.get_by_role("button", name="Проверить готовность")
        rec.scroll_to(check_btn, align=0.5)
        rec.pause(0.25)
        rec.click(check_btn, pause_after=0.1)
        banner = page.get_by_text("Карточка готова к публикации в магазин")
        self.wait_cut(banner, timeout_ms=60000)
        rec.pause(0.4)
        publish = page.get_by_role("button", name="Опубликовать в магазин")
        rec.click(publish, pause_after=0.1)
        open_link = page.get_by_role("link", name="Открыть в магазине").first
        self.wait_cut(open_link, timeout_ms=120000)
        rec.pause(0.4)
        match = re.search(r"ID товара:\s*(\d+)", page.locator(".mp-card-detail").inner_text())
        if match:
            self.listing_ids.append(match.group(1))
        with page.context.expect_page() as new_page_info:
            rec.click(open_link, pause_after=0.0)
        shop_page = new_page_info.value
        shop_page.wait_for_load_state("domcontentloaded")
        time.sleep(3.0)
        shop_page.close()
        rec.pause(0.6)

    def dashboard_flow(self) -> None:
        """Переходит на дашборд, проверяет диагностику, открывает загрузку из стр.5."""
        page = self.page
        rec = self.rec
        rec.click(page.get_by_text("Дашборд", exact=True).first, pause_after=0.8)
        rec.click(page.get_by_role("button", name="Проверить", exact=True), pause_after=1.3)
        rec.click(page.get_by_role("button", name="Показать загрузки"), pause_after=0.1)
        list_column = page.locator(".mp-admin-jobs-column")
        self.wait_cut(list_column.locator(".mp-surface-subtle").first, timeout_ms=60000)
        rec.pause(0.4)
        # Проскроллить в самый низ списка загрузок и перейти на стр. 5.
        rec.scroll_container_to_bottom(list_column, step=120, wait=12)
        rec.pause(0.3)
        rec.click(page.get_by_role("button", name="Страница 5"), pause_after=0.8)
        rec.pause(0.4)
        job_id_text = page.get_by_text(TARGET_ADMIN_JOB).first
        job_id_text.wait_for(state="visible", timeout=15000)
        rec.click(job_id_text, pause_after=0.15)
        side = page.locator(".mp-admin-side-detail")
        side.wait_for(state="visible")
        rec.scroll_container_to_top(side, step=-120, wait=12)
        rec.pause(0.4)

    def pipeline_tab_and_open_wizard(self) -> None:
        """Открывает вкладку «Пайплайн», листает до конца, возвращается и открывает в мастере."""
        page = self.page
        rec = self.rec
        tab = page.get_by_role("tab", name=re.compile(r"Пайплайн"))
        rec.click(tab, pause_after=0.8)
        side = page.locator(".mp-admin-side-detail")
        rec.scroll_container_to_bottom(side, step=120, wait=12)
        rec.pause(0.5)
        rec.scroll_container_to_top(side, step=-120, wait=12)
        rec.pause(0.4)
        rec.click(page.get_by_role("button", name="Открыть в мастере"), pause_after=0.5)
        self.wait_cut(page.get_by_role("heading", name="Проверка карточек"), timeout_ms=60000)
        rec.pause(0.5)

    def run_all(self) -> None:
        """Проходит сценарий ролика целиком в порядке кадров."""
        self.step("themes")
        self.intro_themes()
        self.step("ui locale")
        self.switch_ui_locale()
        self.step("upload catalog")
        self.upload_catalog()
        self.step("wait cards")
        self.wait_cards_and_tools()
        self.step("quality summary")
        self.load_quality_summary()
        self.step("export")
        self.run_export()

        self.step("open shoes")
        self.open_card("кроссовки")
        self.step("card locales")
        self.card_locales()
        self.step("lightbox")
        self.photo_lightbox()
        self.step("fx + ruble")
        self.refresh_fx_and_ruble()
        self.step("regen title")
        self.regenerate_title()
        self.step("edit desc + save")
        self.edit_description_and_save()
        self.step("scroll bottom + approve")
        self.scroll_to_bottom()
        self.approve_card()

        self.step("next to desk")
        self.next_card_until("стол")
        self.step("scroll top + reject")
        self.scroll_to_top()
        self.reject_card()

        self.step("next to laptop")
        self.next_card_until("ноутбук")
        self.step("scroll until back link hidden")
        self.scroll_until_back_link_hidden()
        self.step("regenerate all")
        self.regenerate_all()
        self.step("history first version")
        self.open_history_first_version()
        self.step("history fields + restore")
        self.scroll_history_fields_and_restore()
        self.step("source preview")
        self.open_source_preview()
        self.step("back to catalog")
        self.back_to_catalog()

        self.step("other card")
        self.open_other_card_and_close()
        self.step("media move")
        self.open_media_move_and_scroll()

        # Возврат к ноутбуку и одобрение
        self.step("laptop approve + publish")
        self.open_card("ноутбук")
        self.scroll_to_bottom()
        self.approve_card()
        self.check_readiness_and_publish()

        self.step("dashboard")
        self.dashboard_flow()
        self.step("pipeline + wizard")
        self.pipeline_tab_and_open_wizard()
