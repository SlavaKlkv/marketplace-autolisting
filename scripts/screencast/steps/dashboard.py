"""Дашборд: диагностика, список загрузок, пайплайн, «Открыть в мастере»."""

from __future__ import annotations

import re

from ..config import TARGET_ADMIN_JOB


class DashboardSteps:
    """Дашборд: диагностика, список загрузок, пайплайн, «Открыть в мастере»."""

    def dashboard_flow(self) -> None:
        """Переходит на дашборд, проверяет диагностику, открывает нужную загрузку."""
        page = self.page
        rec = self.rec
        rec.click(page.get_by_text("Дашборд", exact=True).first, pause_after=0.8)
        rec.click(page.get_by_role("button", name="Проверить", exact=True), pause_after=1.3)
        rec.click(page.get_by_role("button", name="Показать загрузки"), pause_after=0.1)
        list_column = page.locator(".mp-admin-jobs-column")
        self.wait_cut(list_column.locator(".mp-surface-subtle").first, timeout_ms=60000)
        rec.pause(0.4)
        # Целевая загрузка (как в прежних роликах: `a508aac8…`). Админка отдаёт
        # 50 последних, и цель со временем уезжает за это окно — тогда открываем
        # её по ID через поле «ID загрузки» (без лишних перещёлкиваний страниц,
        # на которых её нет); если она в списке — находим на нужной странице.
        target = TARGET_ADMIN_JOB
        row = list_column.get_by_text(target, exact=True).first
        if self._has_job(list_column.locator(".mp-surface-subtle"), target):
            rec.scroll_to(row, align=0.5)
            rec.pause(0.25)
        else:
            total_pages = page.locator(".mp-pagination-page").count()
            found_page = None
            for page_no in range(2, max(total_pages, 1) + 1):
                rec.click(page.get_by_role("button", name=f"Страница {page_no}"), pause_after=0.7)
                rec.pause(0.2)
                if self._has_job(list_column.locator(".mp-surface-subtle"), target):
                    found_page = page_no
                    break
            if found_page is None:
                self._open_job_by_id(target)
            else:
                rec.scroll_to(row, align=0.5)
                rec.pause(0.25)
        # Клик по строке — по координатам: locator.click() делает
        # `scrollIntoViewIfNeeded`, а после открытия панели деталей строка сжимается
        # и такой «докрут» даёт лишний рывок.
        if page.locator(".mp-admin-side-detail").count() == 0:
            box = row.bounding_box()
            if box is not None:
                rec.click_point(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
                rec.pause(0.4)
        side = page.locator(".mp-admin-side-detail")
        side.wait_for(state="visible", timeout=15000)
        rec.pause(0.6)

    def _open_job_by_id(self, job_id: str) -> None:
        """Открывает загрузку по ID из поля «ID загрузки» в списке загрузок."""
        page = self.page
        rec = self.rec
        input_box = page.get_by_label("ID загрузки").first
        rec.scroll_to(input_box, align=0.3)
        rec.pause(0.2)
        rec.click(input_box, settle=0.12, pause_after=0.0)
        page.keyboard.press("ControlOrMeta+a")
        rec.pause(0.15)
        page.keyboard.type(job_id, delay=8)
        rec.pause(0.3)
        rec.click(page.get_by_role("button", name="Открыть", exact=True), pause_after=0.8)

    @staticmethod
    def _has_job(rows, job_id: str) -> bool:
        """Есть ли в строках страницы загрузка с указанным `job_id`."""
        for index in range(rows.count()):
            if job_id in rows.nth(index).inner_text():
                return True
        return False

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
        rec.click(page.get_by_role("button", name="Открыть в мастере"), pause_after=0.5)
        self.wait_cut(page.get_by_role("heading", name="Проверка карточек"), timeout_ms=60000)
        rec.pause(0.5)
