"""Дашборд: диагностика, список загрузок, пайплайн, «Открыть в мастере»."""

from __future__ import annotations

import re

from ..config import TARGET_ADMIN_JOB


class DashboardSteps:
    """Дашборд: диагностика, список загрузок, пайплайн, «Открыть в мастере»."""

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
