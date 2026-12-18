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
        """Обновляет курсы, показывает список валют дропдауном и выбирает рубли.

        Нативный `<select>` не раскрываем: системный попап в видеозапись не попадает.
        Вместо этого рисуем собственную панель со всеми валютами поверх страницы
        (см. `_pick_currency`) и кликаем по строке «RUB».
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
        """Показывает список валют поверх страницы в стиле нативного попапа и выбирает `code`.

        Нативный `<select>` не раскрываем: его попап — виджет браузера, в запись
        Playwright (CDP-скринкаст вкладки) он не попадает ни в headless, ни в headed.
        Поэтому рисуем панель под селектом, как у Chrome: ширина по полю, компактные
        строки, галочка у текущей валюты, единственная подсветка под курсором (как
        у нативного списка — следует за мышью, а не копится на пройденных строках).
        После клика по строке ставим значение в `<select>` и шлём `change` для React.
        """
        rec = self.rec
        panel_info = select.evaluate(
            """(el, code) => {
                const rect = el.getBoundingClientRect();
                const codes = [...el.options].map((o) => o.value);
                const cur = el.value;
                const HOVER = '#e5484d';
                const panel = document.createElement('div');
                panel.dataset.demoCurrencyList = 'panel';
                panel.style.cssText = [
                    'position: fixed',
                    `left: ${Math.round(rect.left)}px`,
                    `top: ${Math.round(rect.bottom + 4)}px`,
                    `width: ${Math.max(104, Math.round(rect.width))}px`,
                    'padding: 4px 0',
                    'border-radius: 8px',
                    'background: #2b2b2f',
                    'border: 1px solid rgba(255,255,255,0.08)',
                    'box-shadow: 0 12px 32px rgba(0,0,0,0.55)',
                    'z-index: 2147483000',
                    'font: 13px/1.25 -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif',
                    'color: #f1f1f3',
                    'box-sizing: border-box',
                    'overflow: hidden',
                ].join(';');
                const list = document.createElement('div');
                list.style.cssText = 'max-height: 520px; overflow-y: auto;';
                const rows = [];
                for (const c of codes) {
                    const row = document.createElement('div');
                    row.dataset.demoCurrencyOption = c;
                    row.style.cssText = [
                        'display: flex',
                        'align-items: center',
                        'gap: 6px',
                        'padding: 5px 12px 5px 8px',
                        'cursor: pointer',
                        'white-space: nowrap',
                    ].join(';');
                    const check = document.createElement('span');
                    check.textContent = '✓';
                    check.style.cssText = 'width: 12px; text-align: center; font-size: 12px;';
                    const label = document.createElement('span');
                    label.textContent = c;
                    row.appendChild(check);
                    row.appendChild(label);
                    rows.push({ code: c, row, check });
                    list.appendChild(row);
                }
                const highlight = (hovered) => {
                    for (const item of rows) {
                        const active = item.code === hovered;
                        item.row.style.background = active ? HOVER : 'transparent';
                        item.row.style.color = active ? '#fff' : '#e6e6ea';
                        item.check.style.opacity = item.code === cur ? '1' : '0';
                    }
                };
                panel.appendChild(list);
                panel.addEventListener('mousemove', (event) => {
                    const node = event.target;
                    const hit = node instanceof Element
                        ? node.closest('[data-demo-currency-option]')
                        : null;
                    highlight(hit ? hit.dataset.demoCurrencyOption : undefined);
                });
                highlight(cur);
                document.body.appendChild(panel);
                const target = panel.querySelector(`[data-demo-currency-option="${code}"]`);
                const box = target.getBoundingClientRect();
                return {
                    x: box.left + box.width / 2,
                    y: box.top + box.height / 2,
                };
            }""",
            code,
        )
        rec.pause(0.6)
        rec.move_to(panel_info["x"], panel_info["y"], 0.22)
        rec.pause(0.25)
        self.page.mouse.down()
        self.page.wait_for_timeout(70)
        self.page.mouse.up()
        rec.pause(0.35)
        # Ставим выбранную валюту в select и закрываем панель; React получает обычный
        # change и обновляет черновик (пересчёт суммы по курсу).
        select.evaluate(
            """(el, code) => {
                const setter = Object.getOwnPropertyDescriptor(
                    HTMLSelectElement.prototype, 'value',
                ).set;
                setter.call(el, code);
                el.dispatchEvent(new Event('input', { bubbles: true }));
                el.dispatchEvent(new Event('change', { bubbles: true }));
                for (const p of document.querySelectorAll('[data-demo-currency-list]')) p.remove();
                el.blur();
            }""",
            code,
        )
        self.page.wait_for_timeout(60)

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
