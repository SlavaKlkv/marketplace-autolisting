"""Работа с карточкой: локали, фото, FX, регенерация, правка, решение."""

from __future__ import annotations


class CardEditorSteps:
    """Работа с карточкой: локали, фото, FX, регенерация, правка, решение."""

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
        """Открывает главное фото в превью, долистывает до последнего и закрывает.

        Круг не замыкаем: последний клик «Следующее фото» показал бы снова первое фото.
        После закрытия превью возвращаем главное фото кликом по его миниатюре, чтобы
        в карточке не оставалась последняя фотография и смена на экране была понятной.
        """
        page = self.page
        rec = self.rec
        zone = page.locator(".mp-photo-zone[data-has-media='true']")
        rec.hover(zone)
        rec.click(zone, pause_after=0.5)
        lightbox = page.locator(".mp-photo-lightbox-root")
        lightbox.wait_for(state="visible")
        next_btn = lightbox.get_by_role("button", name="Следующее фото")
        thumbs = lightbox.locator(".mp-photo-lightbox-thumbs .mp-photo-thumb").count()
        for _ in range(max(thumbs - 1, 0)):
            rec.click(next_btn, pause_after=0.4)
        rec.pause(0.25)
        rec.click(lightbox.get_by_role("button", name="Закрыть просмотр"), pause_after=0.5)
        primary = page.locator(".mp-photo-thumbs .mp-photo-thumb[data-primary='true']").first
        rec.click(primary, pause_after=0.5)

    def refresh_fx_and_ruble(self) -> None:
        """Обновляет курсы, показывает все валюты списком и выбирает рубли.

        Нативный `<select>` не кликаем: системный попап в видеозапись не попадает,
        а после `Escape` браузер откатывает значение к прежнему (USD). Поэтому
        временно раскрываем `<select>` как список (`size = число опций`): все валюты
        видны прямо на странице, клик по строке «RUB» даёт React-`change`, затем
        список сворачивается обратно.
        """
        page = self.page
        rec = self.rec
        refresh = page.get_by_role("button", name="Обновить курсы", exact=True)
        rec.scroll_to(refresh, align=0.5)
        rec.pause(0.25)
        rec.click(refresh, pause_after=1.4)
        currency = page.get_by_label("Валюта")
        rec.hover(currency)
        rec.pause(0.25)
        self._pick_currency(currency, "RUB")
        rec.pause(0.7)
        # Пока черновик не сохранён, кнопки регенерации полей дизейблятся — сохраняем.
        rec.click(page.get_by_role("button", name="Сохранить изменения"), pause_after=1.2)

    def _pick_currency(self, select, code: str) -> None:
        """Раскрывает список валют целиком на экране и выбирает строку `code`."""
        page = self.page
        rec = self.rec
        # Раскрытый список — поверх баннеров и соседних полей: поднимаем select в
        # отдельный контекст наложения выше остального содержимого страницы.
        select.evaluate(
            """(el) => {
                el.size = el.options.length;
                el.style.position = 'relative';
                el.style.zIndex = '1000';
                el.style.background = 'var(--mantine-color-body, #fff)';
                el.style.boxShadow = '0 8px 24px rgba(0, 0, 0, 0.45)';
            }"""
        )
        rec.pause(0.6)
        option = select.locator(f"option[value='{code}']")
        box = option.bounding_box()
        if box is None:
            raise RuntimeError(f"Строка валюты {code} не видна в раскрытом списке")
        rec.click_point(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
        rec.pause(0.3)
        select.evaluate(
            """(el) => {
                el.size = 0;
                el.style.position = '';
                el.style.zIndex = '';
                el.style.background = '';
                el.style.boxShadow = '';
                el.blur();
            }"""
        )
        page.wait_for_timeout(60)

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

    def approve_card(self) -> None:
        """Нажимает «Одобрить карточку» на sticky-панели внизу."""
        page = self.page
        rec = self.rec
        rec.click(page.get_by_role("button", name="Одобрить карточку"), pause_after=1.1)

    def reject_card(self) -> None:
        """Нажимает «Отклонить» на текущей карточке."""
        page = self.page
        rec = self.rec
        rec.click(page.get_by_role("button", name="Отклонить", exact=True), pause_after=1.1)
