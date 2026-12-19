"""Дашборд: диагностика, фильтры списка загрузок, пагинация, детали и «Открыть в мастере»."""

from __future__ import annotations

import re

from ..config import TARGET_ADMIN_JOB, VIEWPORT

TARGET_JOB_ID = TARGET_ADMIN_JOB


class DashboardSteps:
    """Дашборд: диагностика, фильтры и пагинация списка загрузок, детали, мастер."""

    def dashboard_flow(self) -> None:
        """Переходит на дашборд, проверяет диагностику, фильтрует и открывает загрузку."""
        page = self.page
        rec = self.rec
        # После снятия витрины экран ровно тот же. Короткая пауза и обычная (быстрая)
        # скорость курсора: клик по вкладке «Дашборд» — к 2-й секунде после возврата,
        # без замедленного ползущего движения на 2 секунды.
        rec.pause(1.6)
        dash = page.get_by_text("Дашборд", exact=True).first
        box = dash.bounding_box()
        if box is None:
            raise RuntimeError("Вкладка «Дашборд» не видна")
        rec.click_point(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
        rec.pause(0.9)
        # Дашборд открываем с самого верха: «Мониторинг обработок», «Диагностика системы»,
        # затем «Загрузки».
        rec.scroll_to_top()
        rec.pause(0.3)
        column = page.locator(".mp-admin-jobs-column")
        self.wait_cut(
            column.locator("[role='button'][aria-expanded]").first,
            timeout_ms=60000,
            pre_pause=0.5,
        )
        rec.pause(0.3)
        self._check_diagnostics()
        self._refresh_jobs_and_dismiss_notice()
        self._filter_stage_and_reset()
        self._scroll_to_bottom_and_jump_to_page(15)

    def _check_diagnostics(self) -> None:
        """Нажимает «Проверить» в «Диагностике системы» и ждёт отчёт (бейджи сервисов)."""
        rec = self.rec
        section = self._diagnostics_section()
        check = section.get_by_role("button", name="Проверить", exact=True)
        rec.click(check, pause_after=0.1)
        # После ответа кнопка меняет подпись на «Обновить», а под заголовком появляются
        # бейджи сервисов (POSTGRES: ok, REDIS: ok, …).
        self.wait_cut(
            section.get_by_role("button", name="Обновить", exact=True),
            timeout_ms=15000,
            pre_pause=0.8,
        )
        rec.pause(0.9)

    def _diagnostics_section(self):
        """Контейнер карточки «Диагностика системы» (в нём кнопка «Проверить»/«Обновить»)."""
        return self.page.get_by_role("heading", name="Диагностика системы").locator(
            "xpath=ancestor::div[contains(@class,'mp-surface')][1]"
        )

    def _refresh_jobs_and_dismiss_notice(self) -> None:
        """Нажимает «Обновить» в шапке списка загрузок и сразу закрывает уведомление."""
        page = self.page
        rec = self.rec
        column = page.locator(".mp-admin-jobs-column")
        refresh = column.get_by_role("button", name="Обновить", exact=True)
        rec.click(refresh, pause_after=0.1)
        # Ручное обновление показывает баннер «Найдено загрузок: N» над тулбаром.
        banner = column.locator(".mp-status-banner").filter(has_text="Найдено загрузок")
        self.wait_cut(banner.first, timeout_ms=15000, pre_pause=0.6)
        rec.pause(0.35)
        close = banner.locator(".mp-status-banner-close").first
        box = close.bounding_box()
        if box is not None:
            rec.click_point(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
        # После закрытия баннера курсор уводим влево в нейтральную зону: иначе, поехав
        # вниз прокруткой, он задевает кнопки «Скопировать ID загрузки» в строках, и
        # всплывает подсказка «Скопировать ID загрузки» — её в кадре быть не должно.
        rec.move_to(VIEWPORT["width"] * 0.30, VIEWPORT["height"] * 0.30, 0.22)
        rec.pause(0.3)

    def _filter_stage_and_reset(self) -> None:
        """Статус «В работе» → этап «Ожидает загрузки» → сортировка → «Сбросить» → архив → реверс."""
        page = self.page
        rec = self.rec
        toolbar = page.locator(".mp-admin-jobs-toolbar")
        self._hold_toolbar_in_frame()
        rec.pause(0.3)
        status_select = toolbar.locator(".mp-admin-jobs-filter--status select")
        rec.pick_option(status_select, "В работе", pause_after=0.34)
        self._keep_toolbar_position()
        # Для группы «В работе» появляется вложенный «Этап».
        stage_select = toolbar.locator(".mp-admin-jobs-filter--stage select")
        rec.pick_option(stage_select, "Идёт обработка", pause_after=0.34)
        self._keep_toolbar_position()
        sort_select = toolbar.locator(".mp-admin-jobs-filter--sort select")
        rec.pick_option(sort_select, "Дата обновления", pause_after=0.34)
        self._keep_toolbar_position()
        # Сброс фильтров возвращает полный список, затем включаем архив и реверс сортировки.
        rec.click(toolbar.locator(".mp-admin-jobs-reset"), pause_after=0.5)
        self._keep_toolbar_position()
        rec.click(page.get_by_label("Показывать архив"), pause_after=0.6)
        self._keep_toolbar_position()
        rec.click(toolbar.locator(".mp-admin-sort-reverse"), pause_after=0.6)
        self._keep_toolbar_position()

    def _toolbar_target_scroll(self) -> float:
        """Целевой scrollY: верх карточки «Загрузки» сразу под шапкой."""
        return float(
            self.page.evaluate(
                """() => {
                    const header = document.querySelector('.mp-shell-header');
                    const heading = [...document.querySelectorAll('h1,h2,h3,h4')]
                        .find((el) => el.textContent.trim() === 'Загрузки');
                    const card = heading ? heading.closest('.mp-surface') : null;
                    const headerBottom = header ? header.getBoundingClientRect().bottom : 0;
                    const top = card ? card.getBoundingClientRect().top + window.scrollY : 0;
                    return Math.max(0, Math.round(top - headerBottom - 8));
                }"""
            )
        )

    def _hold_toolbar_in_frame(self) -> None:
        """Прокручивает окно так, чтобы блок «Загрузки» встал под шапкой целиком.

        По референсу: в кадре заголовок «Загрузки», поле «ID загрузки» и тулбар фильтров
        целиком (без прокрутки до середины): список загрузок начинается под тулбаром.
        """
        target = self._toolbar_target_scroll()
        delta = target - float(self.page.evaluate("() => window.scrollY"))
        if abs(delta) > 4:
            self.rec.scroll_by(delta)
            self.page.wait_for_timeout(120)

    def _keep_toolbar_position(self) -> None:
        """Возвращает окно к «Загрузки под шапкой», если прокрутка уехала при выборе."""
        target = self._toolbar_target_scroll()
        delta = target - float(self.page.evaluate("() => window.scrollY"))
        if abs(delta) > 4:
            self.rec.scroll_by(delta)
            self.page.wait_for_timeout(120)

    def _scroll_to_bottom_and_jump_to_page(self, target_page: int) -> None:
        """Спускается к пагинации, щёлкает «вперёд» до 4-й страницы и вводит номер страницы."""
        page = self.page
        rec = self.rec
        self.scroll_to_bottom()
        next_btn = page.locator(".mp-pagination [aria-label='Следующая страница']")
        # Три клика «вперёд» до 4-й страницы — подряд, без пауз (как в референсе: страницы
        # бегут одна за другой).
        page_number = page.locator(".mp-pagination .mp-pagination-page-editable").first
        for _ in range(3):
            rec.click(next_btn, pause_after=0.0)
        # Убеждаемся, что дошли до 4-й страницы: номер страницы в пагинации должен быть «4».
        for _ in range(40):
            if page_number.inner_text().strip() == "4":
                break
            page.wait_for_timeout(100)
        rec.pause(0.2)
        # Текущая страница — кнопка с вводом номера: клик превращает её в поле ввода.
        current = page.locator(".mp-pagination .mp-pagination-page-editable").first
        rec.click(current, pause_after=0.0)
        page.locator(".mp-pagination-page-input").wait_for(state="visible", timeout=5000)
        rec.pause(0.25)
        page.keyboard.press("ControlOrMeta+a")
        rec.pause(0.12)
        page.keyboard.type(str(target_page), delay=90)
        rec.pause(0.25)
        # Подтверждаем галочкой рядом с полем (Enter тоже сработает).
        submit = page.locator(".mp-pagination-jump-submit").first
        rec.click(submit, pause_after=0.1)
        self.wait_cut(
            page.locator(".mp-pagination"),
            timeout_ms=15000,
            pre_pause=0.6,
        )
        rec.pause(0.6)
        self._open_target_job()

    def _open_target_job(self) -> None:
        """Раскрывает загрузку `TARGET_JOB_ID` в панели деталей справа."""
        page = self.page
        rec = self.rec
        column = page.locator(".mp-admin-jobs-column")
        row = column.locator(".mp-surface-subtle").filter(has_text=TARGET_JOB_ID).first
        row.wait_for(state="visible", timeout=15000)
        # Окно уже внизу (после ввода номера страницы) — строку не прокручиваем: список
        # загрузок под нами, курсор подводим прямо к строке.
        rec.pause(0.25)
        box = row.bounding_box()
        if box is None:
            raise RuntimeError("Строка загрузки не видна")
        rec.click_point(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
        side = page.locator(".mp-admin-side-detail")
        side.wait_for(state="visible", timeout=15000)
        rec.pause(0.6)
        self._bring_workspace_below_header()
        rec.pause(0.4)

    def _bring_workspace_below_header(self) -> None:
        """Прокручивает окно так, чтобы панель дашборда встала целиком под шапкой.

        Панель деталей закреплена (`sticky`, `top: 16px`) и при прокрученном вниз окне
        заезжает под sticky-шапку — тогда её заголовок, «Свернуть» и «Открыть в
        мастере» скрыты.
        """
        info = self.page.evaluate(
            """() => {
                const header = document.querySelector('.mp-shell-header');
                const workspace = document.querySelector('.mp-admin-workspace');
                const headerBottom = header ? header.getBoundingClientRect().bottom : 0;
                const rect = workspace ? workspace.getBoundingClientRect() : null;
                return {
                    y: window.scrollY,
                    top: rect ? rect.top + window.scrollY : 0,
                    gap: Math.round(headerBottom) + 8,
                };
            }"""
        )
        delta = info["top"] - info["gap"] - info["y"]
        if abs(delta) > 8:
            self.rec.scroll_by(delta)
            self.page.wait_for_timeout(120)

    def _tab(self, name: str):
        """Вкладка панели деталей загрузки (с числом в названии — по началу подписи)."""
        side = self.page.locator(".mp-admin-side-detail")
        # Регулярка с якорем по началу подписи: у «Пайплайн»/«Данные»/«Документ» в имени
        # таба ещё число (счётчик), поэтому точного совпадения там нет.
        return side.get_by_role("tab", name=re.compile(rf"^{name}"))

    def job_tabs_and_open_wizard(self) -> None:
        """Проходит вкладки деталей загрузки, поднимается к диагностике и открывает мастер."""
        page = self.page
        rec = self.rec
        side = page.locator(".mp-admin-side-detail")
        # Активна «Обзор»: скроллим панель деталей вниз до карточки «Модели ИИ» (все модели
        # ИИ в кадре), затем обратно наверх, до появления вкладок («Пайплайн»).
        self._scroll_side_to_models()
        rec.pause(0.6)
        self._scroll_side_to_top()
        rec.pause(0.3)
        rec.click(self._tab("Пайплайн"), pause_after=0.8)
        # «Пайплайн»: вниз до конца содержимого, но без показа пагинации блока «Проблемы»
        # (в кадре — последние строки списка проблем), затем обратно наверх до вкладок.
        self._scroll_pipeline_to_end()
        rec.pause(0.6)
        self._scroll_side_to_top()
        rec.pause(0.3)
        # Переходим по вкладкам поочерёдно; на каждой — пауза 2 с, без скролла.
        rec.click(self._tab("Данные"), pause_after=2.0)
        rec.click(self._tab("Документ"), pause_after=2.0)
        # Плавно скроллим панель деталей наверх до положения, где вверху «Свернуть»,
        # «Детали загрузки», счётчики и вкладки (как на референсном кадре).
        self._scroll_side_to_top()
        rec.pause(0.5)
        wizard = side.get_by_role("button", name="Открыть в мастере")
        box = wizard.bounding_box()
        if box is None:
            raise RuntimeError("Кнопка «Открыть в мастере» не видна")
        rec.click_point(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
        rec.pause(0.5)
        self.wait_cut(
            page.get_by_role("heading", name="Проверка карточек"),
            timeout_ms=60000,
            pre_pause=0.3,
        )
        # Страница мастера наследует прокрутку дашборда — поднимаем её к самому верху и
        # держим 2 с: этим ролик и заканчивается.
        rec.scroll_to_top()
        rec.pause(2.0)

    def _scroll_side_to_bottom(self) -> None:
        """Плавно прокручивает панель деталей (`.mp-admin-side-detail`) до конца."""
        self.rec.scroll_container_to_bottom(self.page.locator(".mp-admin-side-detail"))

    def _scroll_side_to_models(self) -> None:
        """Прокручивает «Обзор» вниз до всей карточки «Модели ИИ» (все модели в кадре)."""
        side = self.page.locator(".mp-admin-side-detail")
        metrics = self.rec._container_metrics(side)
        max_scroll = float(metrics["scroll"] - metrics["height"])
        card = side.evaluate(
            """(el) => {
                const h = el.getBoundingClientRect();
                const cards = [...el.querySelectorAll('.mp-surface-subtle')];
                const found = cards.find((c) => (c.textContent || '').includes('Модели ИИ'));
                if (!found) return null;
                const r = found.getBoundingClientRect();
                return { top: (r.top - h.top) + el.scrollTop, height: r.height };
            }"""
        )
        if not card:
            self._scroll_side_to_bottom()
            return
        # Верх карточки моделей — в верхнюю часть кадра: вся карточка с 4 моделями видна.
        target = min(max(float(card["top"]) - 24.0, 0.0), max_scroll)
        delta = target - float(metrics["top"])
        if delta > 4:
            self.rec._smooth_container_scroll(side, delta)
            self.page.wait_for_timeout(120)

    def _scroll_pipeline_to_end(self) -> None:
        """Прокручивает панель деталей вниз по «Пайплайну» — пагинация блока «Проблемы» не в кадре.

        Панель деталей скроллится собственным `scrollTop`; пагинация «Проблем» стоит в
        самом низу. Целимся туда, где внизу кадра — конец списка проблем, а пагинация уже
        не видна (её верх за нижним краем панели).
        """
        side = self.page.locator(".mp-admin-side-detail")
        metrics = self.rec._container_metrics(side)
        max_scroll = float(metrics["scroll"] - metrics["height"])
        box = side.evaluate(
            """(el) => {
                const pag = el.querySelector('.mp-pagination');
                if (!pag) return null;
                const r = pag.getBoundingClientRect();
                const h = el.getBoundingClientRect();
                // где пагинация находится в системе координат содержимого панели
                return { top: (r.top - h.top) + el.scrollTop, height: r.height };
            }"""
        )
        if box:
            # Останавливаемся до появления пагинации: её верх уходит за нижний край панели
            # с запасом 8px — в кадре последние строки списка проблем, пагинации нет.
            target = float(box["top"]) - float(metrics["height"]) + 8.0
            target = min(max(target, 0.0), max_scroll)
        else:
            target = max_scroll
        delta = target - float(metrics["top"])
        if delta > 4:
            self.rec._smooth_container_scroll(side, delta)
            self.page.wait_for_timeout(120)

    def _scroll_side_to_top(self) -> None:
        """Плавно прокручивает панель деталей к началу (вкладки снова в кадре)."""
        self.rec.scroll_container_to_top(self.page.locator(".mp-admin-side-detail"))
