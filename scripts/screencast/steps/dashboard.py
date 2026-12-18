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
        rec.scroll_container_to_bottom(list_column)
        rec.pause(0.3)
        rec.click(page.get_by_role("button", name="Страница 5"), pause_after=0.8)
        rec.pause(0.4)
        job_id = self._pick_admin_job(list_column)
        job_id_text = page.get_by_text(job_id, exact=True).first
        job_id_text.wait_for(state="visible", timeout=15000)
        rec.click(job_id_text, pause_after=0.15)
        side = page.locator(".mp-admin-side-detail")
        side.wait_for(state="visible")
        rec.scroll_container_to_top(side)
        rec.pause(0.4)

    def _pick_admin_job(self, list_column) -> str:
        """Выбирает загрузку на стр. 5: целевую из конфига или первую «Готово к проверке».

        Админка отдаёт 50 последних загрузок (по 10 на страницу), поэтому
        захардкоженный `TARGET_ADMIN_JOB` со временем уезжает за пределы окна —
        тогда берём первую готовую к проверке загрузку на этой странице.
        """
        rows = list_column.locator(".mp-surface-subtle")
        rows.first.wait_for(state="visible", timeout=15000)
        first_ready: str | None = None
        for index in range(rows.count()):
            text = rows.nth(index).inner_text()
            match = re.search(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", text)
            if not match:
                continue
            job_id = match.group(0)
            if job_id == TARGET_ADMIN_JOB:
                return TARGET_ADMIN_JOB
            if first_ready is None and "ГОТОВО К ПРОВЕРКЕ" in text.upper():
                first_ready = job_id
        if first_ready is None:
            raise RuntimeError("На стр. 5 списка загрузок нет загрузки «Готово к проверке»")
        return first_ready

    def pipeline_tab_and_open_wizard(self) -> None:
        """Открывает вкладку «Пайплайн», листает до конца, возвращается и открывает в мастере."""
        page = self.page
        rec = self.rec
        tab = page.get_by_role("tab", name=re.compile(r"Пайплайн"))
        rec.click(tab, pause_after=0.8)
        side = page.locator(".mp-admin-side-detail")
        rec.scroll_container_to_bottom(side)
        rec.pause(0.5)
        rec.scroll_container_to_top(side)
        rec.pause(0.4)
        rec.click(page.get_by_role("button", name="Открыть в мастере"), pause_after=0.5)
        self.wait_cut(page.get_by_role("heading", name="Проверка карточек"), timeout_ms=60000)
        rec.pause(0.5)
