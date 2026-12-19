"""Кастомная панель нативного `<select>` в стиле системного меню Chrome (macOS).

Сам нативный список — виджет браузера, в запись он не попадает (ни headless, ни headed),
поэтому рисуем его в странице поверх поля: ширина по полю, строки размером с текст самого
поля, галочка у текущего значения, красная подсветка наведённой строки.
"""

from __future__ import annotations

from playwright.sync_api import Locator  # pyright: ignore[reportMissingImports]

from ..config import VIEWPORT
from .protocol import TypedMixin


class SelectPopupMixin(TypedMixin):
    """Выбор значения в нативном `<select>` через клик по нарисованной панели опций."""

    # Панель опций нативного `<select>` в стиле системного попапа Chrome (macOS, тёмная
    # тема, красный системный акцент): ширина по полю, строки размером с текст самого поля
    # (шрифт и семейство берутся из select), галочка у текущего значения, красная подсветка
    # наведённой строки с мягкими краями. Сам нативный список — виджет браузера, в запись
    # он не попадает (ни headless, ни headed), поэтому рисуем его в странице поверх поля:
    # текущее значение встаёт на уровне поля, как у меню macOS.
    _OPTION_PANEL_JS = r"""(el, wanted) => {
        for (const p of document.querySelectorAll('[data-demo-select-panel]')) p.remove();
        const rect = el.getBoundingClientRect();
        const css = getComputedStyle(el);
        // zoom компенсируем, как у оверлея курсора: fixed-слой иначе масштабируется вместе с html.
        const rootZoom = parseFloat(getComputedStyle(document.documentElement).zoom) || 1;
        const options = [...el.options].map((o) => ({
            value: o.value,
            label: (o.textContent || '').trim(),
            disabled: o.disabled,
        }));
        const cur = el.value;
        const HIGHLIGHT = 'rgb(253, 70, 76)';
        const TEXT = 'rgb(218, 220, 224)';
        // Как в настоящем меню Chrome: текст строки того же размера, что и текст поля,
        // и той же гарнитуры; шаг строки — как line-height метрика меню (≈1.35em).
        const fontPx = parseFloat(css.fontSize) || 14;
        const ROW_H = Math.round(fontPx * 1.35);
        const PAD = 6;
        const CHECK_W = Math.round(fontPx);
        const GAP = Math.round(fontPx * 0.25);
        const panel = document.createElement('div');
        panel.dataset.demoSelectPanel = 'panel';
        panel.style.cssText = [
            'position: fixed',
            rootZoom !== 1 ? `zoom: ${1 / rootZoom}` : '',
            `left: ${rootZoom !== 1 ? Math.round(rect.left * rootZoom) : Math.round(rect.left)}px`,
            `width: ${Math.round(rect.width)}px`,
            `padding: ${PAD}px 0`,
            `border-radius: ${Math.round(fontPx * 0.55)}px`,
            'background: rgba(42, 45, 48, 0.96)',
            'backdrop-filter: blur(18px)',
            'box-shadow: 0 0 0 1px rgba(255, 255, 255, 0.08), 0 10px 28px rgba(0, 0, 0, 0.5)',
            'z-index: 2147483000',
            `font-family: ${css.fontFamily}`,
            `font-size: ${fontPx}px`,
            `line-height: ${ROW_H}px`,
            'font-weight: 400',
            `color: ${TEXT}`,
            'box-sizing: border-box',
            'overflow: hidden',
        ].join(';');
        const list = document.createElement('div');
        list.style.cssText = 'overflow-y: auto;';
        const rows = [];
        for (const opt of options) {
            const row = document.createElement('div');
            row.dataset.demoSelectOption = opt.value;
            row.style.cssText = [
                'display: flex',
                'align-items: center',
                `gap: ${GAP}px`,
                `height: ${ROW_H}px`,
                `padding: 0 ${Math.round(fontPx * 0.5)}px 0 ${Math.round(fontPx * 0.35)}px`,
                'margin: 0 4px',
                `border-radius: ${Math.round(fontPx * 0.4)}px`,
                'cursor: default',
                'white-space: nowrap',
            ].join(';');
            const check = document.createElement('span');
            check.textContent = '✓';
            check.style.cssText = [
                `flex: 0 0 ${CHECK_W}px`,
                'text-align: center',
                `font-size: ${Math.round(fontPx * 0.92)}px`,
                'font-weight: 600',
                'line-height: 1',
            ].join(';');
            const label = document.createElement('span');
            label.textContent = opt.label;
            row.appendChild(check);
            row.appendChild(label);
            rows.push({ opt, row, check });
            list.appendChild(row);
        }
        panel.appendChild(list);
        const highlight = (hovered) => {
            for (const item of rows) {
                const active = item.opt.value === hovered && !item.opt.disabled;
                item.row.style.background = active ? HIGHLIGHT : 'transparent';
                item.row.style.color = active
                    ? '#ffffff'
                    : item.opt.disabled ? 'rgba(255, 255, 255, 0.38)' : TEXT;
                item.check.style.visibility = item.opt.value === cur ? 'visible' : 'hidden';
            }
        };
        panel.addEventListener('mousemove', (event) => {
            const hit = event.target instanceof Element
                ? event.target.closest('[data-demo-select-option]')
                : null;
            highlight(hit ? hit.dataset.demoSelectOption : undefined);
        });
        document.body.appendChild(panel);
        // Как меню macOS: текущее значение стоит ровно на поле (меню «раскрыто» из него).
        // Не влезает в экран — прижимаем к краю и даём списку внутренний скролл.
        // Высота панели — по фактическому содержимому (дробные шаги строк накапливаются).
        // В CSS-пикселях панели (при zoom<1 их на экране больше), поэтому переводим в них.
        const needed = panel.getBoundingClientRect().height / rootZoom;
        const rowHeights = rows.map((r) => r.row.getBoundingClientRect().height / rootZoom);
        const currentIndex = options.findIndex((o) => o.value === cur);
        const curTop = rowHeights.slice(0, Math.max(currentIndex, 0)).reduce((a, b) => a + b, 0);
        const anchor = PAD + curTop + ROW_H / 2;
        const margin = 6;
        let top = (rect.top + rect.height / 2 - anchor) * rootZoom;
        const bottomLimit = window.innerHeight / rootZoom - margin;
        if (top + needed > bottomLimit) top = Math.max(margin, bottomLimit - needed);
        top = Math.max(margin, top);
        panel.style.top = `${Math.round(top * rootZoom)}px`;
        if (top + needed > bottomLimit) {
            list.style.maxHeight = `${Math.max(ROW_H + PAD, bottomLimit - top - PAD * 2)}px`;
        }
        highlight(cur);
        const target =
            rows.find((r) => r.opt.value === wanted) || rows.find((r) => r.opt.label === wanted);
        if (!target) return null;
        const box = target.row.getBoundingClientRect();
        // Координаты — экранные (для mouse.move), с учётом компенсирующего zoom панели.
        return {
            value: target.opt.value,
            x: (box.left + box.width / 2) * rootZoom,
            y: (box.top + box.height / 2) * rootZoom,
        };
    }"""

    _OPTION_PICK_JS = r"""(el, value) => {
        const setter = Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'value').set;
        setter.call(el, value);
        el.dispatchEvent(new Event('input', { bubbles: true }));
        el.dispatchEvent(new Event('change', { bubbles: true }));
        for (const p of document.querySelectorAll('[data-demo-select-panel]')) p.remove();
        el.blur();
    }"""

    def _option_panel_height(self, select: Locator) -> float:
        """Высота панели опций, которую нарисует `_OPTION_PANEL_JS` (без полей окна)."""
        return float(
            select.evaluate(
                """(el) => {
                    const font = parseFloat(getComputedStyle(el).fontSize) || 14;
                    const row = Math.round(font * 1.35);
                    return row * el.options.length + 12 + 4;
                }"""
            )
        )

    def _fit_option_panel(self, select: Locator) -> None:
        """Поднимает окно, если раскрытый список не поместится до нижнего края кадра.

        Как в настоящем меню Chrome: список открывается целиком (все валюты сразу), без
        внутреннего скролла. В окне 1280×800 длинный список от поля «Валюта» не влезает —
        сначала прокручиваем страницу на нужную величину (сколько позволяет высота
        документа), а курсор после прокрутки подводим к полю заново: клик `pick_option`
        идёт уже в новом положении. Недостающее место (если окно уже у конца) панель
        доберёт, прижавшись к нижнему краю и отдав список во внутренний скролл.
        """
        box = select.bounding_box()
        if box is None:
            return
        needed = self._option_panel_height(select)
        margin = 6
        bottom = box["y"] + box["height"]
        if bottom + needed <= VIEWPORT["height"] - margin:
            return
        # Насколько не хватает места снизу — на столько поднимаем окно (если можно).
        shortfall = bottom + needed - (VIEWPORT["height"] - margin)
        info = self.page.evaluate(
            "() => ({y: window.scrollY, max: Math.max(0, document.documentElement.scrollHeight - window.innerHeight)})"
        )
        reach = max(info["y"] - shortfall, 0.0) - info["y"]
        if abs(reach) < 4:
            return
        self.scroll_by(reach)
        self.page.wait_for_timeout(120)

    def _settle_option_panel(self, select: Locator, info: dict) -> dict:
        """Подкручивает список внутри панели, чтобы выбранная строка не была обрезана.

        Если панель прижата к нижнему краю кадра и весь список не влез (окно уже у
        конца страницы и поднять его не получилось), прокручиваем список так, чтобы
        наведённая строка встала не ниже середины видимой части панели и вернули её
        новые экранные координаты (для `mouse.move`).
        """
        box = select.evaluate(self._OPTION_SCROLL_JS, info)
        if not box:
            return info
        return {"value": info["value"], "x": box["x"], "y": box["y"]}

    _OPTION_SCROLL_JS = r"""(el, info) => {
        const panel = document.querySelector('[data-demo-select-panel]');
        if (!panel) return null;
        const list = panel.firstElementChild;
        const row = panel.querySelector(`[data-demo-select-option="${CSS.escape(info.value)}"]`);
        if (!list || !row) return null;
        if (list.scrollHeight > list.clientHeight + 1) {
            const listRect = list.getBoundingClientRect();
            const rowRect = row.getBoundingClientRect();
            const pad = 24;
            if (rowRect.bottom + pad > listRect.bottom) list.scrollTop += rowRect.bottom + pad - listRect.bottom;
            else if (rowRect.top - pad < listRect.top) list.scrollTop -= listRect.top - (rowRect.top - pad);
        }
        const b = row.getBoundingClientRect();
        const rootZoom = parseFloat(getComputedStyle(document.documentElement).zoom) || 1;
        return {x: (b.left + b.width / 2) * rootZoom, y: (b.top + b.height / 2) * rootZoom};
    }"""

    def pick_option(
        self,
        select: Locator,
        value: str,
        settle: float = 0.4,
        pause_after: float = 0.35,
    ) -> None:
        """Выбирает значение `value` (option.value или подпись) в нативном `<select>`.

        Как пользователь: кликает по полю (фокус + «открытый» список), в появившейся
        поверх поля панели опций (шрифт и строки — как у самого поля) наводит курсор на
        нужную строку и кликает её. Значение ставится в `<select>` штатным `change`, чтобы
        React обновил состояние. Если список не помещается в кадр — окно сначала слегка
        поднимается, чтобы меню открылось целиком.
        """
        select.scroll_into_view_if_needed()
        self._fit_option_panel(select)
        self.click(select, settle=0.12, pause_after=0.0)
        info = select.evaluate(self._OPTION_PANEL_JS, value)
        if info is None:
            raise RuntimeError(f"В списке нет опции «{value}»")
        info = self._settle_option_panel(select, info)
        self.pause(settle)
        self.move_to(info["x"], info["y"], 0.22)
        self.pause(0.22)
        self.page.mouse.down()
        self.page.wait_for_timeout(70)
        self.page.mouse.up()
        select.evaluate(self._OPTION_PICK_JS, info["value"])
        self.pause(pause_after)
