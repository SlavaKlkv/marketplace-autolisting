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
        card_id = self.current_card_id()
        check_btn = page.get_by_role("button", name="Проверить готовность")
        rec.scroll_to(check_btn, align=0.5)
        rec.pause(0.25)
        rec.click(check_btn, pause_after=0.1)
        banner = page.get_by_text("Карточка готова к публикации в магазин")
        self.wait_cut(banner, timeout_ms=60000)
        rec.pause(0.5)
        # Сразу закрываем именно это уведомление готовности крестиком его баннера, чтобы
        # оно не висело при публикации. Кликаем по координатам (без scroll_to): крестик
        # уже в кадре, а скролл к нему дёргал бы страницу вверх. Крестик другого баннера
        # (например, «Карточка одобрена» выше формы) не подходит — он вне потока.
        self._dismiss_readiness_banner()
        publish = page.get_by_role("button", name="Опубликовать в магазин")
        rec.click(publish, pause_after=0.1)
        open_link = page.get_by_role("link", name="Открыть в магазине").first
        self.wait_cut(open_link, timeout_ms=120000)
        rec.pause(0.5)
        match = re.search(r"ID товара:\s*(\d+)", page.locator(".mp-card-detail").inner_text())
        if match:
            self.listing_ids.append(match.group(1))
        # Кликаем по ссылке по-настоящему: она открыта в новой вкладке (`target="_blank"`),
        # поэтому ловим popup, забираем из него адрес витрины и закрываем вкладку —
        # пишется только основная страница, а витрину затем показываем в ней же.
        store_url = None
        popup = None
        try:
            with page.context.expect_page(timeout=15000) as popup_info:
                rec.click(open_link, pause_after=0.3)
            popup = popup_info.value
            popup.wait_for_load_state("domcontentloaded", timeout=15000)
            store_url = popup.url
        except Exception:
            store_url = None
        finally:
            if popup is not None:
                try:
                    popup.close()
                except Exception:
                    pass
        if not store_url:
            store_url = open_link.get_attribute("href")
        if store_url:
            # Витрину показываем в той же (записываемой) вкладке: новая вкладка
            # пишется Playwright отдельным видео и в ролик не попадает.
            page.goto(store_url, wait_until="domcontentloaded")
            rec.pause(3.0)
            # «Закрытие вкладки магазина» возвращает в ту же карточку, что и до
            # перехода: deep-link `job_id` + `card_id` открывает её снова, а затем
            # прокручиваем к низу карточки — где была публикация и «Открыть в магазине».
            job_id = self.job_source[0] if self.job_source else None
            params = []
            if job_id:
                params.append(f"job_id={job_id}")
            if card_id:
                params.append(f"card_id={card_id}")
            return_url = f"{BASE_URL}/?{'&'.join(params)}" if params else f"{BASE_URL}/"
            page.goto(return_url, wait_until="domcontentloaded")
            self.wait_cut(page.locator(".mp-card-detail"), timeout_ms=60000)
            rec.pause(0.5)
            self.scroll_to_bottom()

    def _dismiss_readiness_banner(self) -> None:
        """Закрывает баннер «Карточка готова к публикации в магазин» крестиком его же."""
        page = self.page
        rec = self.rec
        banner = page.get_by_text("Карточка готова к публикации в магазин")
        close = banner.locator("xpath=ancestor::div[contains(@class,'mp-status-banner')]").locator(
            ".mp-status-banner-close"
        )
        box = close.bounding_box() if close.count() > 0 else None
        if box is None:
            return
        rec.click_point(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
        rec.pause(0.3)
