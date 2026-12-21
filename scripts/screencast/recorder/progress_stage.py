"""Шапка прогресса обработки: собственный оверлей этапов поверх React-интерфейса."""

from __future__ import annotations

from playwright.sync_api import Page  # pyright: ignore[reportMissingImports]


class ProgressStageMixin:
    """Этапы шапки прогресса (`files`/`matching`/`cards`) и их снятие."""

    page: Page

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
        "[data-demo-stage='badge']:not(.mantine-Badge-root){display:inline-flex;align-items:center;"
        "height:20px;padding:0 10px;border-radius:999px;font-size:11px;font-weight:700;"
        "text-transform:uppercase;letter-spacing:0.02em;"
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
                const badgeLabel = state.badge.querySelector('.mantine-Badge-label') || state.badge;
                setText(badgeLabel, CFG.badge);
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
