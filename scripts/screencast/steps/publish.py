"""Публикация: готовность, витрина WooCommerce, открытие магазина."""

from __future__ import annotations

import re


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
        self.wait_cut(banner, timeout_ms=120000)
        rec.pause(0.5)
        # Сразу закрываем именно это уведомление готовности крестиком его баннера, чтобы
        # оно не висело при публикации. Кликаем по координатам (без scroll_to): крестик
        # уже в кадре, а скролл к нему дёргал бы страницу вверх. Крестик другого баннера
        # (например, «Карточка одобрена» выше формы) не подходит — он вне потока.
        self._dismiss_readiness_banner()
        publish = page.get_by_role("button", name="Опубликовать в магазин")
        rec.click(publish, pause_after=0.1)
        open_link = page.get_by_role("link", name="Открыть в магазине").first
        self.wait_cut(open_link, timeout_ms=180000)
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
            # «Открыть в магазине» в реальном браузере открывает новую вкладку:
            # основная страница с карточкой остаётся как была. В записи Playwright
            # в кадре только основная страница, поэтому витрину показываем
            # оверлеем-iframe поверх неё: после снятия оверлея на экране ровно то же,
            # что и до перехода (та же карточка, тот же скролл, курсор на месте),
            # без перезагрузки страницы и прокруток.
            self._show_store_overlay(store_url, 3.0)

    def _show_store_overlay(self, store_url: str, seconds: float) -> None:
        """Показывает витрину iframe-оверлеем поверх приложения на `seconds` секунд."""
        page = self.page
        page.evaluate(
            """(url) => {
                const cursor = document.getElementById('__demo_cursor');
                if (cursor) cursor.style.display = 'none';
                const frame = document.createElement('iframe');
                frame.id = '__demo_store_overlay';
                frame.src = url;
                frame.addEventListener('load', () => frame.setAttribute('data-loaded', 'true'));
                // pointer-events:none: курсор после клика по «Открыть в магазине» стоит в левой
                // колонке страницы, и в iframe витрины он оказывался бы ровно над фото товара —
                // WooCommerce включает лупу (zoom) и фото показывается увеличенным обрезком.
                // Витрина декоративна (кликать в ней нельзя), поэтому отдаём события мимо неё.
                frame.style.cssText =
                    'position:fixed;inset:0;width:100vw;height:100vh;border:0;' +
                    'background:#fff;z-index:2147483000;display:block;pointer-events:none';
                document.documentElement.appendChild(frame);
            }""",
            store_url,
        )
        page.wait_for_selector("#__demo_store_overlay[data-loaded='true']", timeout=20000)
        self.rec.pause(seconds)
        page.evaluate(
            """() => {
                const frame = document.getElementById('__demo_store_overlay');
                if (frame) frame.remove();
                const cursor = document.getElementById('__demo_cursor');
                if (cursor) cursor.style.display = '';
            }"""
        )
        # Повторный mousemove в той же точке: браузер заново считает :hover под курсором
        # (подсветка ссылки) и оверлей курсора восстанавливает форму (pointer/default) —
        # после снятия оверлея кадр совпадает с тем, что был до перехода.
        page.mouse.move(self.rec.pos.x, self.rec.pos.y)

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
