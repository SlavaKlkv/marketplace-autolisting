"""Человеческие действия Playwright: курсор, клики, ввод и прокрутка."""

from __future__ import annotations

import math

from playwright.sync_api import Locator, Page  # pyright: ignore[reportMissingImports]

from .config import VIEWPORT

# Скорость плавной прокрутки, px/с: спокойнее прежних 560 — длинные контейнерные
# скроллы (поля версии, предпросмотр источника, панель дашборда) успевают прочитаться.
SCROLL_SPEED = 380.0
SCROLL_MIN_DURATION = 0.28
SCROLL_MAX_DURATION = 4.0


class Point:
    """Координаты указателя на экране."""

    __slots__ = ("x", "y")

    def __init__(self, x: float, y: float) -> None:
        self.x = x
        self.y = y


class Recorder:
    """Ведёт курсор, клавиатуру и прокрутку так, как это делает человек."""

    def __init__(self, page: Page) -> None:
        self.page = page
        self.pos = Point(VIEWPORT["width"] * 0.5, VIEWPORT["height"] * 0.5)

    def move_to(self, x: float, y: float, duration: float = 0.18) -> None:
        """Подводит курсор с кубическим замедлением у цели (ease-out)."""
        start = self.pos
        steps = max(10, int(duration / 0.016))
        step_ms = max(12, int((duration * 1000) / steps))
        for i in range(1, steps + 1):
            t = i / steps
            eased = 1 - math.pow(1 - t, 3)
            self.page.mouse.move(
                start.x + (x - start.x) * eased,
                start.y + (y - start.y) * eased,
            )
            self.page.wait_for_timeout(step_ms)
        self.pos = Point(x, y)

    @staticmethod
    def _scroll_duration(delta: float) -> float:
        """Длительность прокрутки по расстоянию: дальше — дольше, но не бесконечно."""
        return min(SCROLL_MAX_DURATION, max(SCROLL_MIN_DURATION, abs(delta) / SCROLL_SPEED))

    def scroll_by(self, delta: float, duration: float | None = None) -> None:
        """Плавно прокручивает окно на `delta` px rAF-анимацией с равномерной скоростью.

        Скорость постоянная на всём пути (без разгона и торможения): движение читается
        спокойнее, чем ease-out, который в начале «вылетает», а в конце почти стоит.
        Колесо Playwright шлёт дискретные шаги, а браузер применяет их рывками: в записи
        25 fps это выглядит как дёрганье (кадр с шагом, кадр без движения). Анимация через
        requestAnimationFrame обновляет позицию каждый кадр — движение ровное.
        """
        if abs(delta) < 0.5:
            return
        if duration is None:
            duration = self._scroll_duration(delta)
        self.page.evaluate(
            """([delta, duration]) => new Promise((resolve) => {
                const start = window.scrollY;
                const t0 = performance.now();
                const step = (now) => {
                    const k = Math.min(1, (now - t0) / (duration * 1000));
                    window.scrollTo(0, start + delta * k);
                    if (k < 1) requestAnimationFrame(step); else resolve(null);
                };
                requestAnimationFrame(step);
            })""",
            [delta, duration],
        )

    def scroll_to_top(self) -> None:
        """Плавно прокручивает страницу к самому верху (до scrollY = 0)."""
        current = self.page.evaluate("() => window.scrollY")
        if current > 4:
            self.scroll_by(-current)
            self.page.wait_for_timeout(80)

    def _header_bottom(self) -> float:
        """Нижняя граница sticky-шапки: клик по перекрытому ею элементу попадёт в шапку."""
        box = self.page.locator(".mp-shell-header").first.bounding_box()
        return box["y"] + box["height"] if box else 0.0

    def _center_is_free(self, locator: Locator) -> bool:
        """Проверяет, что центр элемента не накрыт sticky-шапкой или нижней панелью."""
        return bool(
            locator.evaluate(
                """(el) => {
                    const r = el.getBoundingClientRect();
                    const x = r.left + r.width / 2;
                    const y = r.top + r.height / 2;
                    if (x < 0 || y < 0 || x > innerWidth || y > innerHeight) return false;
                    const hit = document.elementFromPoint(x, y);
                    if (!hit) return false;
                    if (hit === el || el.contains(hit)) return true;
                    return hit !== document.body && hit !== document.documentElement && hit.contains(el);
                }"""
            )
        )

    def scroll_to(
        self,
        locator: Locator,
        align: float = 0.5,
        tolerance: float = 24,
    ) -> None:
        """Плавно подводит элемент к нужной позиции в кадре при необходимости.

        Если элемент уже целиком виден в окне (и его центр не перекрыт sticky-панелью
        или шапкой), прокрутка не делается: клик по кнопкам нижней панели («Отклонить»,
        «Одобрить карточку», стрелки) не должен утаскивать страницу вниз.
        """
        locator.wait_for(state="visible")
        self.page.wait_for_timeout(40)
        for _ in range(5):
            box = locator.bounding_box()
            if box is None:
                return
            top_limit = self._header_bottom() + 12
            if (
                top_limit <= box["y"]
                and box["y"] + box["height"] <= VIEWPORT["height"]
                and self._center_is_free(locator)
            ):
                return
            delta = box["y"] + box["height"] / 2 - VIEWPORT["height"] * align
            if abs(delta) <= tolerance:
                return
            info = self.page.evaluate(
                "() => ({y: window.scrollY,"
                " max: Math.max(0, document.documentElement.scrollHeight - window.innerHeight)})"
            )
            reach = min(max(info["y"] + delta, 0.0), info["max"]) - info["y"]
            if abs(reach) <= tolerance:
                return
            self.scroll_by(reach)
            self.page.wait_for_timeout(100)

    def hover(
        self,
        locator: Locator,
        duration: float = 0.18,
        settle: float = 0.12,
    ) -> Locator:
        """Плавно наводит курсор на элемент и выдерживает форму указателя."""
        self.scroll_to(locator)
        box = locator.bounding_box()
        if box is None:
            raise RuntimeError("Элемент не виден на странице")
        self.move_to(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2, duration)
        self.pause(settle)
        return locator

    def click(
        self,
        locator: Locator,
        duration: float = 0.18,
        settle: float = 0.12,
        pause_after: float = 0.18,
    ) -> None:
        """Наводит курсор, выдерживает паузу, нажимает с естественным удержанием 70 мс."""
        self.hover(locator, duration, settle)
        self.page.mouse.down()
        self.page.wait_for_timeout(70)
        self.page.mouse.up()
        if pause_after > 0:
            self.pause(pause_after)

    def click_point(self, x: float, y: float, duration: float = 0.16) -> None:
        """Наводит курсор в точку и нажимает с удержанием 70 мс (пункт раскрытого списка)."""
        self.move_to(x, y, duration)
        self.pause(0.12)
        self.page.mouse.down()
        self.page.wait_for_timeout(70)
        self.page.mouse.up()

    def type_text(
        self,
        locator: Locator,
        text: str,
        delay: float = 30,
        pause_after: float = 0.16,
    ) -> None:
        """Ставит каретку кликом, выдерживает паузу и набирает текст посимвольно."""
        self.click(locator, settle=0.12, pause_after=0.0)
        self.page.wait_for_timeout(120)
        self.page.keyboard.press("ControlOrMeta+a")
        self.page.keyboard.type(text, delay=delay)
        if pause_after > 0:
            self.pause(pause_after)

    def pause(self, seconds: float) -> None:
        """Пауза для чтения результата действия."""
        self.page.wait_for_timeout(int(seconds * 1000))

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

    def scroll_amount(self, delta: float, duration: float | None = None) -> None:
        """Плавно листает страницу на заданное расстояние."""
        self.scroll_by(delta, duration=duration)
        self.pause(0.10)

    _STAGE_CSS = (
        "[data-demo-stage='panel']{display:flex;flex-direction:column;gap:var(--mantine-spacing-xs,10px)}"
        "[data-demo-stage='row'],[data-demo-stage='desc-row']{display:flex;align-items:center;"
        "justify-content:space-between;gap:var(--mantine-spacing-xs,10px);flex-wrap:wrap}"
        "[data-demo-stage='desc-row']{min-height:22px}"
        "[data-demo-stage='row-end']{display:flex;align-items:center;justify-content:flex-end;"
        "gap:var(--mantine-spacing-xs,10px);flex-wrap:wrap}"
        "[data-demo-stage='progress']{position:relative;height:8px;border-radius:var(--mantine-radius-default,4px);"
        "overflow:hidden;display:flex}"
        "[data-mantine-color-scheme='dark'] [data-demo-stage='progress']{"
        "background-color:var(--mantine-color-dark-4,#262a33)}"
        "[data-mantine-color-scheme='light'] [data-demo-stage='progress']{"
        "background-color:var(--mantine-color-gray-2,#f1f3f5)}"
        "[data-demo-stage='progress-fill']{height:100%;background-color:var(--mantine-color-mono-filled,#f3f4f6);"
        "width:0%;transition:none}"
        "[data-demo-stage='text-dim']{margin:0;font-size:var(--mantine-font-size-sm,14px);"
        "line-height:var(--mantine-line-height-sm,1.55);color:var(--mantine-color-dimmed,#888)}"
        "[data-demo-stage='text-pct']{margin:0 0 0 auto;font-size:var(--mantine-font-size-sm,14px);"
        "line-height:var(--mantine-line-height-sm,1.55);font-weight:600}"
        "[data-demo-stage='text-xs']{margin:0;font-size:var(--mantine-font-size-xs,12px);"
        "line-height:var(--mantine-line-height-xs,1.4);color:var(--mantine-color-dimmed,#888)}"
        "[data-demo-stage='badge']{display:inline-flex;align-items:center;height:28px;padding:0 12px;"
        "border-radius:var(--mantine-radius-default,4px);font-size:var(--mantine-font-size-sm,14px);"
        "font-weight:600;text-transform:uppercase;letter-spacing:0.02em;"
        "background-color:var(--mantine-color-gray-light);color:var(--mantine-color-gray-light-color)}"
    )

    _STAGE_JS = r"""(args) => {
        const { kind, duration, total, css } = args;
        // Снимаем предыдущий этап: останавливаем observer/анимацию, возвращаем React-узлы
        // и удаляем свои элементы (прошлый «этап» мог быть другим).
        for (const st of window.__demoStates || []) {
            st.stop = true;
            if (st.observer) st.observer.disconnect();
            for (const el of st.hidden || []) {
                if (el && el.style) { el.style.display = ''; el.style.visibility = ''; }
            }
            for (const el of st.owned || []) {
                if (el && el.parentElement) el.remove();
            }
        }
        window.__demoStates = [];
        for (const el of document.querySelectorAll('[data-demo-stage]')) el.remove();

        const CFG = {
            files: {
                heading: 'Обработка файлов',
                active: 1,
                badge: 'Идёт обработка',
                desc: 'Извлекаем товары, фотографии и характеристики из каталога.',
                hint: 'Разбираем страницы каталога и ищем товары — это займёт немного времени.',
            },
            matching: {
                heading: 'Сопоставление товаров',
                active: 2,
                spinner: true,
                hint: 'Объединяем совпадения и готовим товары к созданию карточек…',
            },
            cards: {
                heading: 'Создание карточек',
                active: 3,
                stageLine: 'Создание карточек',
            },
        }[kind];
        const STAGE_HEADINGS = [
            'Обработка файлов', 'Создание карточек', 'Сопоставление товаров',
            'Проверка карточек', 'Повтор оставшихся файлов',
        ];

        if (!document.getElementById('mp-demo-stage-style')) {
            const st = document.createElement('style');
            st.id = 'mp-demo-stage-style';
            st.textContent = css;
            document.head.appendChild(st);
        }
        if (!document.getElementById('mp-demo-spin-style')) {
            const st = document.createElement('style');
            st.id = 'mp-demo-spin-style';
            st.textContent = '@keyframes mp-demo-spin{to{transform:rotate(360deg)}}';
            document.head.appendChild(st);
        }

        // Своя шапка этапа целиком: полосу, подписи и проценты рисуем сами, а React-овую
        // часть (блок под заголовком) прячем — иначе React своим таймером перезаписывает
        // ширину/текст, и на экране две полосы и скачущие цифры.
        const mk = (tag, stage, text) => {
            const node = document.createElement(tag);
            node.dataset.demoStage = stage;
            if (text != null) node.textContent = text;
            return node;
        };
        const panel = mk('div', 'panel', null);
        let pctP = null;
        let filesLine = null;
        let counterP = null;
        let fill = null;
        const bar = () => {
            const root = mk('div', 'progress', null);
            fill = mk('div', 'progress-fill', null);
            root.appendChild(fill);
            return root;
        };
        if (kind === 'files') {
            const row = mk('div', 'desc-row', null);
            row.appendChild(mk('p', 'text-dim', CFG.desc));
            pctP = mk('p', 'text-pct', null);
            row.appendChild(pctP);
            panel.appendChild(row);
            panel.appendChild(bar());
            const hintRow = mk('div', 'row', null);
            hintRow.appendChild(mk('p', 'text-xs', CFG.hint));
            filesLine = mk('p', 'text-xs', null);
            hintRow.appendChild(filesLine);
            panel.appendChild(hintRow);
        } else if (kind === 'matching') {
            const hintRow = mk('div', 'row', null);
            hintRow.appendChild(mk('p', 'text-xs', CFG.hint));
            filesLine = mk('p', 'text-xs', null);
            hintRow.appendChild(filesLine);
            panel.appendChild(hintRow);
        } else {
            const pctRow = mk('div', 'row', null);
            pctP = mk('p', 'text-pct', null);
            pctRow.appendChild(pctP);
            panel.appendChild(pctRow);
            panel.appendChild(bar());
            counterP = mk('p', 'text-xs', null);
            panel.appendChild(counterP);
            panel.appendChild(mk('p', 'text-xs', 'Текущий этап: ' + CFG.stageLine));
            const filesRow = mk('div', 'row-end', null);
            filesLine = mk('p', 'text-xs', null);
            filesRow.appendChild(filesLine);
            panel.appendChild(filesRow);
        }

        const state = {
            start: performance.now(), duration, stop: false, observer: null,
            hidden: [], owned: [panel], badge: null, spinner: null,
        };
        window.__demoStates = [state];
        window.__demoProgress = state;

        const heading = () => [...document.querySelectorAll('h1, h2, h3, h4')]
            .find((el) => STAGE_HEADINGS.includes(el.textContent.trim()));
        const setText = (el, wanted) => {
            if (el && el.textContent !== wanted) el.textContent = wanted;
        };
        const setStyle = (el, prop, value) => {
            if (el.style[prop] !== value) el.style[prop] = value;
        };
        const hide = (el, prop) => {
            if (!el || el.dataset && el.dataset.demoStage) return;
            const prev = el.style[prop];
            if (prev !== (prop === 'display' ? 'none' : 'hidden')) {
                el.style[prop] = prop === 'display' ? 'none' : 'hidden';
                if (!state.hidden.includes(el)) state.hidden.push(el);
            }
        };
        const setStepStyles = () => {
            for (const n of [1, 2, 3]) {
                const el = document.querySelector(`[data-stage-step="${n}"]`);
                if (!el) continue;
                const active = n === CFG.active;
                const completed = n < CFG.active;
                el.setAttribute('data-stage-state', active ? 'active' : completed ? 'completed' : 'pending');
                if (active) el.setAttribute('aria-current', 'step');
                else el.removeAttribute('aria-current');
                setStyle(el, 'backgroundColor', active
                    ? 'var(--mantine-primary-color-filled)'
                    : completed ? 'var(--mantine-primary-color-light)' : 'transparent');
                setStyle(el, 'color', active
                    ? 'var(--mantine-color-body)'
                    : completed
                        ? 'var(--mantine-primary-color-light-color)'
                        : 'var(--mantine-color-dimmed)');
                setStyle(el, 'border', active
                    ? '1px solid var(--mantine-primary-color-filled)'
                    : completed
                        ? '1px solid var(--mantine-primary-color-light-color)'
                        : '1px solid var(--mantine-color-default-border)');
                const conn = el.parentElement && el.parentElement.querySelector('[aria-hidden="true"]');
                if (conn) setStyle(conn, 'backgroundColor', completed
                    ? 'var(--mantine-primary-color-filled)'
                    : 'var(--mantine-color-default-border)');
            }
        };
        const ensureBadge = (group, title) => {
            const reactBadge = [...group.querySelectorAll('.mantine-Badge-root')]
                .find((b) => !b.dataset.demoStage);
            if (CFG.badge) {
                if (reactBadge) {
                    if (!window.__demoBadgeTemplate) window.__demoBadgeTemplate = reactBadge.outerHTML;
                    const label = reactBadge.querySelector('.mantine-Badge-label') || reactBadge;
                    setText(label, CFG.badge);
                    if (state.badge && state.badge.parentElement) state.badge.remove();
                    return;
                }
                if (!state.badge) {
                    const tpl = window.__demoBadgeTemplate;
                    if (tpl) {
                        const holder = document.createElement('div');
                        holder.innerHTML = tpl;
                        state.badge = holder.firstElementChild;
                        state.badge.dataset.demoStage = 'badge';
                    } else {
                        state.badge = mk('span', 'badge', CFG.badge);
                    }
                    state.owned.push(state.badge);
                }
                setText(state.badge, CFG.badge);
                if (state.badge.parentElement !== group) group.appendChild(state.badge);
                return;
            }
            for (const b of group.querySelectorAll('.mantine-Badge-root')) hide(b, 'display');
            if (state.badge) state.badge.remove();
        };
        const ensureSpinner = (group, title) => {
            const loaders = [...group.querySelectorAll('.mantine-Loader-root')];
            const reactLoader = loaders.find((l) => !l.dataset.demoStage);
            if (CFG.spinner) {
                if (reactLoader) {
                    if (state.spinner && state.spinner.parentElement) state.spinner.remove();
                    return;
                }
                if (!state.spinner) {
                    const sp = document.createElement('span');
                    sp.dataset.demoStage = 'spinner';
                    sp.className = 'mantine-Loader-root';
                    sp.setAttribute('role', 'status');
                    sp.setAttribute('aria-label', 'Выполняется…');
                    sp.style.cssText =
                        'display:inline-block;width:18px;height:18px;' +
                        'border:2px solid var(--mantine-color-default-border,#555);' +
                        'border-top-color:var(--mantine-primary-color-filled,#228be6);' +
                        'border-radius:50%;animation:mp-demo-spin .7s linear infinite;vertical-align:middle';
                    state.spinner = sp;
                    state.owned.push(sp);
                }
                if (state.spinner.parentElement !== group) title.insertAdjacentElement('afterend', state.spinner);
                return;
            }
            for (const l of loaders) hide(l, 'display');
        };
        const hideContentStack = (row) => {
            const stack = row.parentElement;
            if (!stack) return;
            for (const child of stack.children) {
                if (child === panel || child === row) continue;
                if (!child.classList.contains('mantine-Stack-root')) continue;
                if (child.classList.contains('mp-surface-subtle')) continue;
                if (child.querySelector('[data-stage-step]')) continue;
                if ((child.textContent || '').includes('Товары из каталога')) continue;
                hide(child, 'display');
            }
        };
        const apply = () => {
            if (state.stop) return;
            const title = heading();
            if (!title) return;
            const group = title.parentElement;
            const row = group && group.parentElement;
            const stack = row && row.parentElement;
            if (!group || !row || !stack) return;
            setText(title, CFG.heading);
            if (panel.parentElement !== stack) stack.insertBefore(panel, row.nextSibling);
            hideContentStack(row);
            if (state.badge && state.badge.parentElement && state.badge.parentElement !== group) {
                state.badge.remove();
            }
            if (state.spinner && state.spinner.parentElement && state.spinner.parentElement !== group) {
                state.spinner.remove();
            }
            ensureSpinner(group, title);
            ensureBadge(group, title);
            setStepStyles();
            // Шкала доходит до 100% заранее (первая 70% длительности) и держится
            // до конца этапа и 0.4 с паузы после: иначе последние кадры этапа
            // попадали на 98-99%, и казалось, что полоса не доходит до конца.
            const ramp = Math.max(0.1, duration * 0.7);
            const k = duration > 0
                ? Math.min(1, Math.max(0, (performance.now() - state.start) / (ramp * 1000)))
                : 1;
            const pct = Math.round(100 * k);
            const done = Math.min(total, Math.floor((pct * total) / 100));
            if (pctP) setText(pctP, `${CFG.heading}: ${pct}%`);
            if (fill) {
                const w = pct + '%';
                if (fill.style.width !== w) fill.style.width = w;
            }
            if (kind === 'files') {
                setText(filesLine, `Обработано файлов: ${done} из ${total}`);
            } else if (kind === 'cards') {
                setText(counterP, `Создано карточек: ${done} из ${total}`);
                setText(filesLine, `Обработано файлов: ${total} из ${total}`);
            } else {
                setText(filesLine, `Обработано файлов: ${total} из ${total}`);
            }
            if (state.observer) state.observer.takeRecords();
        };
        const tick = () => {
            if (state.stop) return;
            apply();
            requestAnimationFrame(tick);
        };
        state.observer = new MutationObserver(apply);
        state.observer.observe(document.body, { subtree: true, childList: true, characterData: true });
        requestAnimationFrame(tick);
    }"""

    def run_progress_stage(self, kind: str, duration: float = 2.0, total: int = 3) -> None:
        """Показывает этап шапки прогресса целиком (заголовок, шаг, полоса, подписи).

        Бэкенд на прогретом кэше уходит из «Обработки файлов» в «Сопоставление товаров»
        и «Создание карточек» раньше конца анимации, поэтому шапку этапа рисуем сами:
        подменяем заголовок/шаг/бейдж, блок под заголовком (описание, полоса, проценты,
        подсказки) прячем и вставляем на его место свой — React его не перезаписывает.
        `kind`: `files` — этап 1 с полосой и процентом; `matching` — этап 2 со спиннером;
        `cards` — этап 3 с полосой, счётчиком и строкой этапа. Шкала набегает за 70%
        `duration`, остальное время (и пауза до `stop_progress()`) держим 100%.
        """
        self.page.evaluate(
            self._STAGE_JS,
            {"kind": kind, "duration": duration, "total": total, "css": self._STAGE_CSS},
        )
        self.page.wait_for_timeout(int(duration * 1000))

    def fast_forward_progress(self, duration: float = 1.8, total: int = 3) -> None:
        """Показывает этап «Обработка файлов» с набегающей шкалой 0→100%."""
        self.run_progress_stage("files", duration, total)

    def show_matching_stage(self, duration: float = 2.0, total: int = 3) -> None:
        """Показывает этап «Сопоставление товаров» (спиннер, без полосы)."""
        self.run_progress_stage("matching", duration, total)

    def show_card_creation_stage(self, duration: float = 2.4, total: int = 3) -> None:
        """Показывает этап «Создание карточек»: полоса 0→100%, счётчик и строка этапа."""
        self.run_progress_stage("cards", duration, total)

    def stop_progress(self) -> None:
        """Останавливает показ этапа и возвращает React-овую шапку на место."""
        self.page.evaluate(
            """() => {
                for (const p of window.__demoStates || []) {
                    p.stop = true;
                    if (p.observer) p.observer.disconnect();
                    for (const el of p.hidden || []) {
                        if (el && el.style) { el.style.display = ''; el.style.visibility = ''; }
                    }
                    for (const el of p.owned || []) {
                        if (el && el.parentElement) el.remove();
                    }
                }
                window.__demoStates = [];
                window.__demoProgress = null;
                for (const el of document.querySelectorAll('[data-demo-stage]')) el.remove();
                const h = [...document.querySelectorAll('h1,h2,h3,h4')]
                    .find((x) => ['Сопоставление товаров', 'Создание карточек'].includes(x.textContent.trim()));
                if (h) h.textContent = 'Создание карточек';
            }"""
        )

    def _smooth_container_scroll(self, container: Locator, delta: float, duration: float | None = None) -> None:
        """Плавно прокручивает скролл-контейнер на `delta` px rAF-анимацией (равномерно)."""
        if abs(delta) < 0.5:
            return
        if duration is None:
            duration = self._scroll_duration(delta)
        container.evaluate(
            """(el, [delta, duration]) => new Promise((resolve) => {
                const start = el.scrollTop;
                const t0 = performance.now();
                const step = (now) => {
                    const k = Math.min(1, (now - t0) / (duration * 1000));
                    el.scrollTop = start + delta * k;
                    if (k < 1) requestAnimationFrame(step); else resolve(null);
                };
                requestAnimationFrame(step);
            })""",
            [delta, duration],
        )

    def _container_metrics(self, container: Locator) -> dict[str, float]:
        """scrollTop/высота видимой части/полная высота скролл-контейнера."""
        return container.evaluate("(el) => ({top: el.scrollTop, height: el.clientHeight, scroll: el.scrollHeight})")

    def scroll_container_to_bottom(self, container: Locator) -> None:
        """Прокручивает собственный скролл-контейнер (панель, модалку) до конца."""
        self._move_over(container)
        metrics = self._container_metrics(container)
        self._smooth_container_scroll(container, metrics["scroll"] - metrics["height"] - metrics["top"])
        self.pause(0.10)

    def scroll_container_to_top(self, container: Locator) -> None:
        """Прокручивает собственный скролл-контейнер до начала."""
        self._move_over(container)
        metrics = self._container_metrics(container)
        self._smooth_container_scroll(container, -metrics["top"])
        self.pause(0.10)

    def scroll_container_to_center(self, container: Locator, element: Locator) -> None:
        """Плавно прокручивает скролл-контейнер, ставя `element` по центру его окна."""
        box = container.bounding_box()
        el_box = element.bounding_box()
        if box is None or el_box is None:
            raise RuntimeError("Элемент или контейнер не видны")
        delta = (el_box["y"] + el_box["height"] / 2) - (box["y"] + box["height"] / 2)
        if abs(delta) > 4:
            self._smooth_container_scroll(container, delta)
        self.pause(0.15)

    def scroll_container_to_element(self, container: Locator, element: Locator) -> None:
        """Прокручивает собственный скролл-контейнер, пока элемент не попадёт в кадр.

        Сдвиг считается по краям элемента (а не по направлению «выше/ниже» с полем допуска):
        у границы элемент мог не помещаться ни на пиксель, и колесо дёргалось туда-обратно,
        пока не кончится лимит шагов.
        """
        self._move_over(container)
        margin = 8
        for _ in range(8):
            box = container.bounding_box()
            if box is None:
                raise RuntimeError("Контейнер не виден")
            el_box = element.bounding_box()
            if el_box is None:
                break
            top = box["y"] + margin
            bottom = box["y"] + box["height"] - margin
            if top <= el_box["y"] and el_box["y"] + el_box["height"] <= bottom:
                break
            if el_box["y"] < top:
                delta = el_box["y"] - top
            else:
                delta = el_box["y"] + el_box["height"] - bottom
            before = container.evaluate("(el) => el.scrollTop")
            self._smooth_container_scroll(container, delta)
            self.pause(0.15)
            after = container.evaluate("(el) => el.scrollTop")
            if abs(after - before) < 1:
                break
        self.pause(0.3)
        box = container.bounding_box()
        if box is not None:
            self.move_to(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)

    def _move_over(self, container: Locator) -> None:
        """Плавно ставит курсор в центр контейнера, чтобы прокрутка относилась именно к нему.

        Именно `move_to`, а не мгновенный `page.mouse.move`: мгновенный перенос — это
        телепорт курсора на экране (и `self.pos` рассинхронизируется с оверлеем).
        """
        box = container.bounding_box()
        if box is None:
            raise RuntimeError("Контейнер не виден")
        self.move_to(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
