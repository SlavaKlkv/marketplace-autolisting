"""Публикация: готовность, витрина WooCommerce, открытие магазина."""

from __future__ import annotations

import re

from ..config import BASE_URL


class PublishSteps:
    """Публикация: готовность, витрина WooCommerce, открытие магазина."""

    def check_readiness_and_publish(self) -> None:
        """Проверяет готовность, публикует в WooCommerce и открывает товар в магазине."""
        page = self.page
        rec = self.rec
        check_btn = page.get_by_role("button", name="Проверить готовность")
        rec.scroll_to(check_btn, align=0.5)
        rec.pause(0.25)
        rec.click(check_btn, pause_after=0.1)
        banner = page.get_by_text("Карточка готова к публикации в магазин")
        self.wait_cut(banner, timeout_ms=60000)
        rec.pause(0.4)
        publish = page.get_by_role("button", name="Опубликовать в магазин")
        rec.click(publish, pause_after=0.1)
        open_link = page.get_by_role("link", name="Открыть в магазине").first
        self.wait_cut(open_link, timeout_ms=120000)
        rec.pause(0.4)
        match = re.search(r"ID товара:\s*(\d+)", page.locator(".mp-card-detail").inner_text())
        if match:
            self.listing_ids.append(match.group(1))
        store_url = open_link.get_attribute("href")
        if store_url:
            # Витрину показываем в том же окне: новая вкладка (`target="_blank"`)
            # пишется Playwright отдельным видео и в ролик не попадает.
            page.goto(store_url, wait_until="domcontentloaded")
            rec.pause(3.0)
            job_id = self.job_source[0] if self.job_source else None
            return_url = f"{BASE_URL}/?job_id={job_id}" if job_id else f"{BASE_URL}/"
            page.goto(return_url, wait_until="domcontentloaded")
            self.wait_cut(page.locator(".mp-shell-header"), timeout_ms=60000)
            rec.pause(0.6)
