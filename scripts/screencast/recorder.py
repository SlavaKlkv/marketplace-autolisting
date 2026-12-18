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
        """Плавно прокручивает окно на `delta` px rAF-анимацией (ease-out).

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
                const ease = (k) => 1 - Math.pow(1 - k, 3);
                const step = (now) => {
                    const k = Math.min(1, (now - t0) / (duration * 1000));
                    window.scrollTo(0, start + delta * ease(k));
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

    def scroll_amount(self, delta: float, duration: float | None = None) -> None:
        """Плавно листает страницу на заданное расстояние."""
        self.scroll_by(delta, duration=duration)
        self.pause(0.10)

    def fast_forward_progress(self, duration: float = 1.8) -> None:
        """Быстро проматывает показанный процент обработки от 0 до 100.

        Реальная обработка каталога идёт долго; чтобы зритель видел не «застывшие
        0% → 100%», а набегающую шкалу, анимируем текст процента и полосу прогресса
        прямо на странице за `duration` секунд (ease-out). Приложение параллельно
        обновляет те же узел и переменную из состояния React, поэтому MutationObserver
        сразу возвращает наше значение; после 100% держим 100% до `stop_progress()`.
        """
        self.page.evaluate(
            """(duration) => {
                const ease = (k) => 1 - Math.pow(1 - k, 3);
                const state = { start: performance.now(), duration, stop: false, observer: null };
                window.__demoProgress = state;
                const pctNow = () => Math.round(100 * ease(
                    Math.min(1, (performance.now() - state.start) / (duration * 1000)),
                ));
                const apply = () => {
                    if (state.stop) return;
                    const pct = pctNow();
                    const bar = document.querySelector('[role="progressbar"]');
                    if (bar && bar.style.getPropertyValue('--progress-section-width') !== pct + '%') {
                        bar.style.setProperty('--progress-section-width', pct + '%');
                    }
                    const text = [...document.querySelectorAll('p, span, div')]
                        .find((el) => el.children.length === 0 && /:\\s*\\d+%$/.test(el.textContent.trim()));
                    if (text) {
                        const wanted = text.textContent.replace(/\\d+%$/, pct + '%');
                        if (text.textContent !== wanted) text.textContent = wanted;
                    }
                };
                const tick = () => {
                    if (state.stop) return;
                    apply();
                    requestAnimationFrame(tick);
                };
                state.observer = new MutationObserver(apply);
                state.observer.observe(document.body, {
                    subtree: true,
                    childList: true,
                    characterData: true,
                    attributes: true,
                    attributeFilter: ['style'],
                });
                requestAnimationFrame(tick);
            }""",
            duration,
        )
        # Анимация запускается в фоне: дожидаемся конца шкалы, чтобы вырезка ожидания
        # (после этого шага) не съела сам проматываемый прогресс.
        self.page.wait_for_timeout(int(duration * 1000))

    def show_matching_stage(self, duration: float = 2.0) -> None:
        """Показывает этап «Сопоставление товаров» (спиннер, без полосы прогресса).

        Реальное сопоставление идёт доли секунды; чтобы зритель увидел средний этап
        пайплайна, подменяем шапку `JobProgressHeader` на `duration` секунд: заголовок
        «Сопоставление товаров», реальный спиннер Mantine, активный шаг 2, без
        прогресс-бара и процента, с подсказкой «Объединяем совпадения…». Сдерживаем
        React через MutationObserver (как `fast_forward_progress`), пока `stop_progress()`
        не вернёт шапку к этапу «Создание карточек».
        """
        self.page.evaluate(
            r"""(duration) => {
                const MATCH = 'Сопоставление товаров';
                const HEADINGS = ['Обработка файлов', 'Создание карточек', MATCH];
                const HINT = 'Объединяем совпадения и готовим товары к созданию карточек…';
                const state = { start: performance.now(), duration, stop: false, observer: null, stageHidden: [] };
                window.__demoProgress = state;
                const heading = () => [...document.querySelectorAll('h1, h2, h3, h4')]
                    .find((el) => HEADINGS.includes(el.textContent.trim()));
                const setStage = () => {
                    for (const n of [1, 2, 3]) {
                        const el = document.querySelector(`[data-stage-step="${n}"]`);
                        if (!el) continue;
                        el.setAttribute('data-stage-state', n < 2 ? 'completed' : n === 2 ? 'active' : 'pending');
                        if (n === 2) el.setAttribute('aria-current', 'step');
                        else el.removeAttribute('aria-current');
                    }
                };
                const apply = () => {
                    if (state.stop) return;
                    const h = heading();
                    if (!h) return;
                    if (h.textContent.trim() !== MATCH) h.textContent = MATCH;
                    const group = h.parentElement;
                    // Спиннер: настоящий Mantine Loader (`aria-label="Выполняется…"`); если
                    // React уже его отрисовал — берём его, иначе создаём такой же.
                    const loaders = [...group.querySelectorAll('.mantine-Loader-root')];
                    const real = loaders.find((el) => !el.dataset.demoMatching);
                    for (const el of loaders) {
                        if (el.dataset.demoMatching === 'spinner' && real) el.remove();
                    }
                    if (!real && !group.querySelector('[data-demo-matching="spinner"]')) {
                        const sp = document.createElement('span');
                        sp.dataset.demoMatching = 'spinner';
                        sp.className = 'mantine-Loader-root';
                        sp.setAttribute('role', 'status');
                        sp.setAttribute('aria-label', 'Выполняется…');
                        sp.style.cssText =
                            'display:inline-block;width:18px;height:18px;margin-left:8px;' +
                            'border:2px solid var(--mantine-color-default-border,#555);' +
                            'border-top-color:var(--mantine-primary-color-filled,#228be6);' +
                            'border-radius:50%;animation:mp-demo-spin .7s linear infinite;vertical-align:middle';
                        group.appendChild(sp);
                    }
                    // Прогресс-бар и его подписи на этапе сопоставления скрыты (в UI их нет).
                    const bar = document.querySelector('[role="progressbar"]');
                    if (bar) {
                        let sec = bar;
                        while (sec.parentElement && sec.parentElement.tagName === 'DIV'
                            && !sec.parentElement.querySelector('h1, h2, h3, h4')) {
                            sec = sec.parentElement;
                        }
                        if (sec.style.display !== 'none') {
                            sec.style.display = 'none';
                            state.stageHidden.push(sec);
                        }
                    }
                    // Строку «Текущий этап: …» и счётчики процента/карточек на этом этапе
                    // тоже не показываем, а строку сопоставления подставляем в шапку.
                    for (const el of document.querySelectorAll('p, span, div')) {
                        if (el.children.length) continue;
                        const txt = el.textContent.trim();
                        const isMeta = /:\s*\d+%$/.test(txt)
                            || txt.startsWith('Создано карточек:')
                            || txt.startsWith('Текущий этап:')
                            || txt.startsWith('Обработано файлов:');
                        if (isMeta && el.style.visibility !== 'hidden') {
                            el.style.visibility = 'hidden';
                            state.stageHidden.push(el);
                        }
                    }
                    // Прячем встроенную строку-подсказку (React может отрисовать её на этом
                    // этапе — иначе она дублирует нашу подсказку под заголовком).
                    for (const el of document.querySelectorAll('p, span, div')) {
                        if (el.children.length === 0 && el.textContent.trim() === HINT
                            && !el.dataset.demoMatching && el.style.visibility !== 'hidden') {
                            el.style.visibility = 'hidden';
                            state.stageHidden.push(el);
                        }
                    }
                    if (!group.querySelector('[data-demo-matching="hint"]')) {
                        // Подсказка «Объединяем совпадения…» — в ту же строку-обёртку, что
                        // заголовок (в UI её показывает `matchingWaitingCards` под шапкой).
                        const hint = document.createElement('div');
                        hint.dataset.demoMatching = 'hint';
                        hint.textContent = HINT;
                        hint.style.cssText =
                            'font-size: 12px; color: var(--mantine-color-dimmed, #888);' +
                            'flex-basis: 100%; margin-top: 4px;';
                        group.appendChild(hint);
                    }
                    const hintEl = group.querySelector('[data-demo-matching="hint"]');
                    if (hintEl && hintEl.previousElementSibling !== h) {
                        // Подсказка идёт после спиннера: h2 → Loader → подсказка → кнопки.
                        const sp = group.querySelector('.mantine-Loader-root');
                        const anchor = sp && sp.parentElement === group ? sp : h;
                        if (anchor.nextSibling !== hintEl) group.insertBefore(hintEl, anchor.nextSibling);
                    }

                    setStage();
                };
                if (!document.getElementById('mp-demo-spin-style')) {
                    const st = document.createElement('style');
                    st.id = 'mp-demo-spin-style';
                    st.textContent = '@keyframes mp-demo-spin{to{transform:rotate(360deg)}}';
                    document.head.appendChild(st);
                }
                const tick = () => {
                    if (state.stop) return;
                    apply();
                    requestAnimationFrame(tick);
                };
                state.observer = new MutationObserver(apply);
                state.observer.observe(document.body, { subtree: true, childList: true, characterData: true });
                requestAnimationFrame(tick);
            }""",
            duration,
        )
        self.page.wait_for_timeout(int(duration * 1000))

    def stop_progress(self) -> None:
        """Останавливает анимацию процента и фейковый этап (`fast_forward_progress`)."""
        self.page.evaluate(
            """() => {
                const p = window.__demoProgress;
                if (!p) return;
                p.stop = true;
                if (p.observer) p.observer.disconnect();
                window.__demoProgress = null;
                for (const el of document.querySelectorAll('[data-demo-matching]')) el.remove();
                for (const el of (p.stageHidden || [])) {
                    if (el && el.style) { el.style.display = ''; el.style.visibility = ''; }
                }
                // Заголовок вернёт React на следующем рендере (этап «Создание карточек»).
                const h = [...document.querySelectorAll('h1,h2,h3,h4')]
                    .find((x) => x.textContent.trim() === 'Сопоставление товаров');
                if (h) h.textContent = 'Создание карточек';
            }"""
        )

    def _smooth_container_scroll(self, container: Locator, delta: float, duration: float | None = None) -> None:
        """Плавно прокручивает скролл-контейнер на `delta` px rAF-анимацией (ease-out)."""
        if abs(delta) < 0.5:
            return
        if duration is None:
            duration = self._scroll_duration(delta)
        container.evaluate(
            """(el, [delta, duration]) => new Promise((resolve) => {
                const start = el.scrollTop;
                const t0 = performance.now();
                const ease = (k) => 1 - Math.pow(1 - k, 3);
                const step = (now) => {
                    const k = Math.min(1, (now - t0) / (duration * 1000));
                    el.scrollTop = start + delta * ease(k);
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
            self.page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)

    def _move_over(self, container: Locator) -> None:
        """Ставит курсор в центр контейнера, чтобы прокрутка относилась именно к нему."""
        box = container.bounding_box()
        if box is None:
            raise RuntimeError("Контейнер не виден")
        self.page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
