"""Дашборд: диагностика, список загрузок, пайплайн, «Открыть в мастере»."""

from __future__ import annotations

import re

from ..config import API_URL, TARGET_ADMIN_JOB

JOBS_PER_PAGE = 10


class DashboardSteps:
    """Дашборд: диагностика, список загрузок, пайплайн, «Открыть в мастере»."""

    def dashboard_flow(self) -> None:
        """Переходит на дашборд, проверяет диагностику, открывает нужную загрузку."""
        page = self.page
        rec = self.rec
        # После закрытия витрины экран ровно тот же, что и до перехода: без прокруток
        # плавно (за ~2 с) подводим курсор к вкладке «Дашборд» в шапке и переключаемся.
        dash = page.get_by_text("Дашборд", exact=True).first
        box = dash.bounding_box()
        if box is None:
            raise RuntimeError("Вкладка «Дашборд» не видна")
        rec.move_to(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2, 2.0)
        rec.pause(0.2)
        page.mouse.down()
        page.wait_for_timeout(70)
        page.mouse.up()
        rec.pause(0.9)
        # Дашборд после переключения поднимаем до самого верха («Мониторинг обработок»),
        # и только потом идём к диагностике и списку.
        rec.scroll_to_top()
        rec.pause(0.3)
        rec.click(page.get_by_role("button", name="Проверить", exact=True), pause_after=1.3)
        rec.click(page.get_by_role("button", name="Показать загрузки"), pause_after=0.1)
        list_column = page.locator(".mp-admin-jobs-column")
        self.wait_cut(list_column.locator(".mp-surface-subtle").first, timeout_ms=60000)
        rec.pause(0.4)
        # Целевая загрузка (как в прежних роликах: `a508aac8…`). Админка отдаёт
        # 50 последних; если цель среди них — сразу переходим на её страницу
        # пагинации и открываем строку (без перебора промежуточных страниц).
        # Если её в списке нет — спускаемся в самый низ, возвращаемся к полю
        # «ID загрузки» и открываем по ID.
        target = TARGET_ADMIN_JOB
        page_no = self._target_job_page(target)
        if page_no is not None:
            if page_no > 1:
                rec.click(page.get_by_role("button", name=f"Страница {page_no}"), pause_after=0.7)
                rec.pause(0.2)
            row = list_column.get_by_text(target, exact=True).first
            rec.scroll_to(row, align=0.5)
            rec.pause(0.25)
            # Клик по строке — по координатам: locator.click() делает
            # `scrollIntoViewIfNeeded`, а после открытия панели деталей строка сжимается
            # и такой «докрут» даёт лишний рывок.
            box = row.bounding_box()
            if box is not None:
                rec.click_point(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
                rec.pause(0.4)
        else:
            self.scroll_to_bottom()
            rec.pause(0.5)
            self._open_job_by_id(target)
        side = page.locator(".mp-admin-side-detail")
        side.wait_for(state="visible", timeout=15000)
        rec.pause(0.6)
        self._bring_workspace_below_header()
        rec.pause(0.5)

    def _bring_workspace_below_header(self) -> None:
        """Прокручивает окно так, чтобы панель дашборда встала целиком под шапкой.

        Панель деталей закреплена (`sticky`, `top: 16px`) и при прокрученном вниз окне
        заезжает под sticky-шапку — тогда её заголовок и «Открыть в мастере» скрыты.
        Если окно уже вверху/панель не перекрыта, прокрутка не делается.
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

    def _target_job_page(self, job_id: str) -> int | None:
        """Номер страницы списка загрузок с `job_id` (None — загрузки нет среди 50 последних).

        Страница списка получает последние 50 загрузок через `/api/v1/admin/jobs`;
        номер страницы считается по позиции в этом порядке с учётом размера страницы
        (`JOBS_PER_PAGE = 10`). Так сценарий сразу кликает нужную страницу пагинации,
        а не листает все подряд.
        """
        try:
            response = self.page.request.get(f"{API_URL}/api/v1/admin/jobs", params={"limit": 50})
            if not response.ok:
                return None
            jobs = response.json()
        except Exception:
            return None
        if not isinstance(jobs, list):
            return None
        ids = [job.get("id") for job in jobs if isinstance(job, dict)]
        if job_id not in ids:
            return None
        return ids.index(job_id) // JOBS_PER_PAGE + 1

    def _open_job_by_id(self, job_id: str) -> None:
        """Открывает загрузку по ID из поля «ID загрузки» в списке загрузок."""
        page = self.page
        rec = self.rec
        input_box = page.get_by_label("ID загрузки").first
        rec.scroll_to(input_box, align=0.3)
        rec.pause(0.25)
        rec.click(input_box, settle=0.12, pause_after=0.0)
        page.keyboard.press("ControlOrMeta+a")
        rec.pause(0.15)
        # Ввод ID вручную: посимвольно и размеренно, чтобы было читаемо в ролике.
        page.keyboard.type(job_id, delay=55)
        rec.pause(0.35)
        rec.click(page.get_by_role("button", name="Открыть", exact=True), pause_after=0.8)

    def pipeline_tab_and_open_wizard(self) -> None:
        """Открывает вкладку «Пайплайн», листает до конца, возвращается и открывает в мастере."""
        page = self.page
        rec = self.rec
        tab = page.get_by_role("tab", name=re.compile(r"Пайплайн"))
        rec.click(tab, pause_after=0.8)
        side = page.locator(".mp-admin-side-detail")
        rec.scroll_container_to_bottom(side)
        rec.pause(0.6)
        # Панель перед «Открыть в мастере» сама не возвращается: прокручиваем её к
        # началу мягко, чтобы шаги пайплайна были видны перед переходом.
        rec.scroll_container_to_top(side)
        rec.pause(0.5)
        # Окно докручиваем до самого верха: панель встаёт под шапкой целиком, а
        # «Открыть в мастере» (маршрут в мастер) откроется тоже в самом верху страницы.
        rec.scroll_to_top()
        rec.pause(0.4)
        # Клик по координатам, а не `click()`: кнопка стоит вплотную под sticky-шапкой,
        # и `scroll_to` перед кликом пытался «поднять» её к середине окна — страница
        # дёргалась вверх. Кнопка уже в кадре, просто наводим курсор и нажимаем.
        wizard = page.get_by_role("button", name="Открыть в мастере")
        box = wizard.bounding_box()
        if box is None:
            raise RuntimeError("Кнопка «Открыть в мастере» не видна")
        rec.click_point(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
        rec.pause(0.5)
        self.wait_cut(page.get_by_role("heading", name="Проверка карточек"), timeout_ms=60000)
        rec.pause(0.5)
