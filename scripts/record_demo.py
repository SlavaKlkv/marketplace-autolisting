"""Запись полного демо-скринкаста Marketplace AutoListing в docs/assets/demo.mp4.

Механика (векторный курсор macOS, плавное ведение, естественные скорости, вырезка
статичных ожиданий) перенесена из скилла screencast-recording. Сценарий проходит весь
путь карточки: загрузка каталога, проверка карточек, локали, медиа, FX, регенерация,
история версий, источники, публикация в WooCommerce и диагностика загрузки в дашборде.
"""

from __future__ import annotations

import base64
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import time

from playwright.sync_api import Locator, Page, sync_playwright  # pyright: ignore[reportMissingImports]

ROOT = Path(__file__).resolve().parent.parent
OUTPUT_MP4 = ROOT / "docs" / "assets" / "demo.mp4"
BASE_URL = "http://localhost:5173"
API_URL = "http://localhost:8000"
DEMO_FILES_DIR = Path("/Users/slavakulikov/Desktop/mpa/товары для демо/дл скрнкст")
TARGET_ADMIN_JOB = "a508aac8-a3b0-468f-9982-af790fe552e9"

VIEWPORT = {"width": 1280, "height": 800}
SCROLL_STEP = 24
SCROLL_WAIT_MS = 16

CURSOR_SVGS: dict[str, tuple[str, int, int, float, float]] = {
    "default": (
        '<svg xmlns="http://www.w3.org/2000/svg" width="20" height="28" viewBox="0 0 24 34">'
        '<defs><filter id="s" x="-20%" y="-20%" width="150%" height="150%">'
        '<feDropShadow dx="0" dy="1.2" stdDeviation="1.1" flood-color="#000" flood-opacity="0.38"/>'
        "</filter></defs>"
        '<path d="M3.5 2.5 L3.5 25.5 L9.2 20.0 L13.4 29.2 L16.7 27.7 L12.5 18.6 L19.8 18.6 Z" '
        'fill="#111111" stroke="#ffffff" stroke-width="1.9" stroke-linejoin="round" filter="url(#s)"/>'
        "</svg>",
        20,
        28,
        0.14,
        0.07,
    ),
    "pointer": (
        '<svg xmlns="http://www.w3.org/2000/svg" width="22" height="26" viewBox="0 0 28 32">'
        '<defs><filter id="s" x="-20%" y="-20%" width="150%" height="150%">'
        '<feDropShadow dx="0" dy="1.2" stdDeviation="1.1" flood-color="#000" flood-opacity="0.32"/>'
        "</filter></defs>"
        '<path d="M10.2 2.2 C8.8 2.2 7.8 3.2 7.8 4.6 L7.8 15.6 L5.6 13.3 C4.5 12.2 2.7 12.3 1.8 13.4 '
        "C1.0 14.3 1.1 15.7 2.0 16.6 L8.6 24.4 C9.6 25.6 11.1 26.3 12.7 26.3 L19.2 26.3 "
        "C22.4 26.3 24.8 23.8 24.8 20.5 L24.8 12.8 C24.8 11.4 23.8 10.4 22.5 10.4 "
        "C21.8 10.4 21.1 10.7 20.7 11.2 C20.5 10.0 19.5 9.1 18.2 9.1 "
        "C17.4 9.1 16.7 9.5 16.2 10.1 C15.9 8.9 14.9 8.1 13.6 8.1 "
        'C13.2 8.1 12.8 8.2 12.5 8.3 L12.5 4.6 C12.5 3.2 11.5 2.2 10.2 2.2 Z" '
        'fill="#ffffff" stroke="#111111" stroke-width="1.6" stroke-linejoin="round" filter="url(#s)"/>'
        '<path d="M12.5 10.5 L12.5 16.2 M16.2 10.5 L16.2 16.2 M20.5 11.5 L20.5 16.5" '
        'stroke="#111111" stroke-width="1.3" stroke-linecap="round"/>'
        "</svg>",
        22,
        26,
        0.36,
        0.07,
    ),
    "text": (
        '<svg xmlns="http://www.w3.org/2000/svg" width="14" height="26" viewBox="0 0 16 30">'
        '<path d="M4.5 4.5 C6.2 4.5 7.4 5.2 8 6.4 C8.6 5.2 9.8 4.5 11.5 4.5 '
        "M4.5 25.5 C6.2 25.5 7.4 24.8 8 23.6 C8.6 24.8 9.8 25.5 11.5 25.5 "
        'M8 6.4 L8 23.6 M5.6 15 L10.4 15" '
        'fill="none" stroke="#ffffff" stroke-width="3.6" stroke-linecap="round" stroke-linejoin="round"/>'
        '<path d="M4.5 4.5 C6.2 4.5 7.4 5.2 8 6.4 C8.6 5.2 9.8 4.5 11.5 4.5 '
        "M4.5 25.5 C6.2 25.5 7.4 24.8 8 23.6 C8.6 24.8 9.8 25.5 11.5 25.5 "
        'M8 6.4 L8 23.6 M5.6 15 L10.4 15" '
        'fill="none" stroke="#111111" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/>'
        "</svg>",
        14,
        26,
        0.50,
        0.50,
    ),
    "grabbing": (
        '<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 28 28">'
        '<defs><filter id="s" x="-20%" y="-20%" width="150%" height="150%">'
        '<feDropShadow dx="0" dy="1.2" stdDeviation="1.1" flood-color="#000" flood-opacity="0.32"/>'
        "</filter></defs>"
        '<path d="M7.5 11.5 C6.3 11.5 5.4 12.4 5.4 13.6 L5.4 17.8 C5.4 21.8 8.6 24.8 12.6 24.8 L16.2 24.8 '
        "C20.0 24.8 22.8 21.9 22.8 18.0 L22.8 11.6 C22.8 10.3 21.8 9.3 20.5 9.3 "
        "C19.8 9.3 19.2 9.6 18.8 10.1 C18.5 8.8 17.5 8.0 16.2 8.0 C15.4 8.0 14.7 8.4 14.3 9.0 "
        "C14.0 7.9 13.0 7.2 11.8 7.2 C10.5 7.2 9.5 8.2 9.5 9.5 L9.5 11.8 "
        'C9.0 11.6 8.2 11.5 7.5 11.5 Z" '
        'fill="#ffffff" stroke="#111111" stroke-width="1.6" stroke-linejoin="round" filter="url(#s)"/>'
        "</svg>",
        24,
        24,
        0.50,
        0.50,
    ),
}


class Point:
    """Координаты указателя на экране."""

    __slots__ = ("x", "y")

    def __init__(self, x: float, y: float) -> None:
        self.x = x
        self.y = y


def cursor_assets() -> dict[str, dict[str, object]]:
    """Кодирует векторные SVG-формы курсора macOS в data URI."""
    assets: dict[str, dict[str, object]] = {}
    for name, (svg, width, height, hot_x, hot_y) in CURSOR_SVGS.items():
        data = base64.b64encode(svg.encode("utf-8")).decode("ascii")
        assets[name] = {
            "src": f"data:image/svg+xml;base64,{data}",
            "width": width,
            "height": height,
            "hotX": hot_x,
            "hotY": hot_y,
        }
    return assets


CURSOR_LAYER_JS = """
(assets) => {
  const layer = document.createElement('div');
  layer.id = '__demo_cursor';
  Object.assign(layer.style, {
    position: 'fixed',
    left: '0px',
    top: '0px',
    zIndex: '2147483647',
    pointerEvents: 'none',
    transform: 'translate(-1000px, -1000px)',
  });

  const images = {};
  for (const [name, info] of Object.entries(assets)) {
    const img = new Image();
    img.src = info.src;
    Object.assign(img.style, {
      position: 'absolute',
      display: 'none',
      width: info.width + 'px',
      height: info.height + 'px',
      left: -Math.round(info.width * info.hotX) + 'px',
      top: -Math.round(info.height * info.hotY) + 'px',
    });
    images[name] = img;
    layer.append(img);
  }

  const show = (name) => {
    for (const [key, img] of Object.entries(images)) {
      img.style.display = key === name ? 'block' : 'none';
    }
  };
  show('default');

  const mount = () => {
    const root = document.documentElement;
    if (!root) return;
    const z = parseFloat(getComputedStyle(root).zoom) || 1;
    layer.style.zoom = z !== 1 ? String(1 / z) : '1';
    if (!layer.isConnected) root.append(layer);
  };
  mount();
  document.addEventListener('DOMContentLoaded', mount);

  let lastX = -1000;
  let lastY = -1000;
  window.__demoCursor = {
    shape: 'default',
    move(x, y) {
      lastX = x;
      lastY = y;
      mount();
      layer.style.transform = `translate(${Math.round(x)}px, ${Math.round(y)}px)`;
      const el = document.elementFromPoint(x, y);
      let shape = 'default';
      if (el) {
        const css = getComputedStyle(el).cursor;
        if (css === 'pointer') shape = 'pointer';
        else if (css === 'text') shape = 'text';
        else if (css === 'grab' || css === 'grabbing') shape = 'grabbing';
      }
      this.shape = shape;
      show(shape);
    },
    refresh() {
      if (lastX >= 0 && lastY >= 0) this.move(lastX, lastY);
    },
  };

  document.addEventListener(
    'mousemove',
    (event) => window.__demoCursor.move(event.clientX, event.clientY),
    true,
  );
  document.addEventListener(
    'scroll',
    () => window.__demoCursor.refresh(),
    true,
  );
}
"""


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

    def _wheel_by(self, delta: float, step: int = SCROLL_STEP, wait: int = SCROLL_WAIT_MS) -> None:
        """Прокручивает окно равномерными шагами колеса."""
        direction = 1 if delta > 0 else -1
        remaining = abs(delta)
        while remaining > 0.5:
            amount = min(step, remaining)
            self.page.mouse.wheel(0, direction * amount)
            self.page.wait_for_timeout(wait)
            remaining -= amount

    def _header_bottom(self) -> float:
        """Нижняя граница sticky-шапки: клик по перекрытому ею элементу попадёт в шапку."""
        box = self.page.locator(".mp-shell-header").first.bounding_box()
        return box["y"] + box["height"] if box else 0.0

    def scroll_to(
        self,
        locator: Locator,
        align: float = 0.5,
        tolerance: float = 24,
    ) -> None:
        """Плавно подводит элемент к нужной позиции в кадре при необходимости."""
        locator.wait_for(state="visible")
        self.page.wait_for_timeout(40)
        for _ in range(5):
            box = locator.bounding_box()
            if box is None:
                return
            top_limit = self._header_bottom() + 12
            if top_limit <= box["y"] and box["y"] + box["height"] <= VIEWPORT["height"] - 40:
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
            self._wheel_by(reach)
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

    def scroll_amount(self, delta: float, step: int = SCROLL_STEP, wait: int = SCROLL_WAIT_MS) -> None:
        """Плавно листает страницу колесом на заданное расстояние."""
        self._wheel_by(delta, step=step, wait=wait)
        self.pause(0.10)

    def scroll_container_to_bottom(self, container: Locator, step: int = 48, wait: int = 12) -> None:
        """Прокручивает собственный скролл-контейнер (панель, модалку) до конца колесом."""
        box = container.bounding_box()
        if box is None:
            raise RuntimeError("Контейнер не виден")
        self.page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
        guard = 0
        while guard < 80:
            guard += 1
            before = container.evaluate("(el) => el.scrollTop")
            self.page.mouse.wheel(0, step)
            self.page.wait_for_timeout(wait)
            after = container.evaluate("(el) => el.scrollTop")
            if after == before:
                break
        self.pause(0.10)

    def scroll_container_to_element(self, container: Locator, element: Locator, step: int = 24, wait: int = 16) -> None:
        """Прокручивает собственный скролл-контейнер колесом, пока элемент не попадёт в кадр."""
        box = container.bounding_box()
        if box is None:
            raise RuntimeError("Контейнер не виден")
        self.page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
        for _ in range(120):
            el_box = element.bounding_box()
            if (
                el_box is not None
                and box["y"] + 8 <= el_box["y"]
                and el_box["y"] + el_box["height"] <= box["y"] + box["height"] - 8
            ):
                break
            direction = -1 if el_box is not None and el_box["y"] < box["y"] else 1
            before = container.evaluate("(el) => el.scrollTop")
            self.page.mouse.wheel(0, direction * step)
            self.page.wait_for_timeout(wait)
            after = container.evaluate("(el) => el.scrollTop")
            if before == after:
                break
        self.page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)

    def scroll_container_to_top(self, container: Locator, step: int = -48, wait: int = 12) -> None:
        """Прокручивает собственный скролл-контейнер до начала колесом."""
        box = container.bounding_box()
        if box is None:
            raise RuntimeError("Контейнер не виден")
        self.page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
        guard = 0
        while guard < 80:
            guard += 1
            before = container.evaluate("(el) => el.scrollTop")
            self.page.mouse.wheel(0, step)
            self.page.wait_for_timeout(wait)
            after = container.evaluate("(el) => el.scrollTop")
            if after == before or after <= 0:
                break
        self.pause(0.10)


def convert_webm_to_mp4(
    webm_path: Path,
    mp4_path: Path,
    trim_start: float = 0.0,
    cuts: list[tuple[float, float]] | None = None,
) -> None:
    """Конвертирует запись Playwright WebM в MP4 (H.264, yuv420p, faststart) с вырезкой пауз."""
    mp4_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = ["ffmpeg", "-y", "-i", str(webm_path)]

    valid_cuts = sorted((max(trim_start, s), e) for s, e in (cuts or []) if e > max(trim_start, s))
    if valid_cuts:
        segments: list[tuple[float, float | None]] = []
        cursor = trim_start
        for start, end in valid_cuts:
            if start > cursor + 0.05:
                segments.append((cursor, start))
            cursor = max(cursor, end)
        segments.append((cursor, None))

        filters: list[str] = []
        concat_inputs: list[str] = []
        for idx, (seg_start, seg_end) in enumerate(segments):
            trim_expr = f"trim=start={seg_start:.2f}"
            if seg_end is not None:
                trim_expr += f":end={seg_end:.2f}"
            filters.append(f"[0:v]{trim_expr},setpts=PTS-STARTPTS[v{idx}]")
            concat_inputs.append(f"[v{idx}]")
        filters.append(f"{''.join(concat_inputs)}concat=n={len(segments)}:v=1:a=0[v]")
        cmd.extend(["-filter_complex", ";".join(filters), "-map", "[v]"])
    elif trim_start > 0:
        cmd.extend(["-ss", f"{trim_start:.2f}"])

    cmd.extend(
        [
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-preset",
            "medium",
            "-crf",
            "22",
            "-movflags",
            "+faststart",
            str(mp4_path),
        ]
    )
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)


DEMO_JOB_COLUMNS = (
    "product_card_changes",
    "products",
    "source_documents",
    "product_match_candidates",
    "ai_result_cache_entries",
    "processing_quality_reports",
    "outbox_events",
    "export_artifacts",
    "price_conversions",
    "product_cards",
    "product_media",
    "catalog_profile_assignments",
    "processing_stage_runs",
    "field_evidence",
    "processing_issues",
    "ai_usage_records",
    "marketplace_exports",
    "marketplace_price_submissions",
    "field_review_items",
    "user_clarifications",
    "price_observations",
    "marketplace_publications",
)


def cleanup_demo_run(job_id: str, listing_ids: list[str]) -> None:
    """Удаляет созданную прогоном загрузку из DEV-БД и её товары из локального WooCommerce."""
    for table in DEMO_JOB_COLUMNS:
        subprocess.run(
            [
                "docker",
                "exec",
                "mpa-dev-postgres-1",
                "psql",
                "-U",
                "postgres",
                "-d",
                "autolisting_dev",
                "-c",
                f"DELETE FROM {table} WHERE processing_job_id='{job_id}';",
            ],
            check=False,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    subprocess.run(
        [
            "docker",
            "exec",
            "mpa-dev-postgres-1",
            "psql",
            "-U",
            "postgres",
            "-d",
            "autolisting_dev",
            "-c",
            f"DELETE FROM processing_jobs WHERE id='{job_id}';",
        ],
        check=False,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    if listing_ids:
        ids = ",".join(listing_ids)
        subprocess.run(
            [
                "docker",
                "exec",
                "mpa-dev-backend-1",
                "python",
                "-c",
                "import json, httpx\n"
                "c = json.load(open('/run/woocommerce/credentials.json'))\n"
                f"for i in [{ids}]:\n"
                "    httpx.delete(f'http://woocommerce/wp-json/wc/v3/products/{i}', "
                "params={'force': 'true'}, auth=(c['username'], c['app_password']), timeout=30)\n",
            ],
            check=False,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    print(f"Cleanup job {job_id} done (listings: {listing_ids or 'none'})")


class DemoRunner:
    """Сценарий записи: шаги ролика и вырезание статичных ожиданий."""

    def __init__(self, page: Page, rec: Recorder, recording_started: float) -> None:
        self.page = page
        self.rec = rec
        self.recording_started = recording_started
        self.cuts: list[tuple[float, float]] = []
        self.job_id: str | None = None
        self.job_source: list[str] = []
        self.listing_ids: list[str] = []

    def now(self) -> float:
        """Секунды от старта записи (для вырезания статичных интервалов)."""
        return time.monotonic() - self.recording_started

    def step(self, title: str) -> None:
        """Печатает шаг сценария в консоль для отладки прогона."""
        print(f"[{self.now():6.1f}s] {title}", flush=True)

    def wait_cut(self, locator: Locator, state: str = "visible", timeout_ms: int = 180000) -> None:
        """Дожидается элемента, вырезая статическое ожидание (после 1.2 с показа состояния)."""
        self.rec.pause(1.2)
        cut_start = self.now()
        locator.first.wait_for(state=state, timeout=timeout_ms)
        cut_end = self.now()
        if cut_end - cut_start > 0.25:
            self.cuts.append((cut_start, cut_end))

    def wait_cut_until(self, predicate, timeout_s: float = 180.0) -> None:
        """Дожидается выполнения предиката (True), вырезая статическое ожидание."""
        self.rec.pause(2.0)
        cut_start = self.now()
        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            if predicate():
                break
            self.page.wait_for_timeout(150)
        cut_end = self.now()
        if cut_end - cut_start > 0.25:
            self.cuts.append((cut_start, cut_end))

    # --- Шаги сценария ---

    def intro_themes(self) -> None:
        """Темы оформления по схеме скилла: тёмная → светлая (1.0s) → системная (0.6s)."""
        page = self.page
        rec = self.rec
        rec.pause(1.0)
        rec.click(page.get_by_role("button", name="Светлая тема"), pause_after=1.0)
        rec.click(page.get_by_role("button", name="Как в системе"), pause_after=0.6)

    def switch_ui_locale(self) -> None:
        """Язык интерфейса: EN → 中文 → RU."""
        page = self.page
        rec = self.rec
        locale_bar = page.locator(".mp-shell-locale")
        rec.click(locale_bar.get_by_text("EN", exact=True), pause_after=0.8)
        rec.click(locale_bar.get_by_text("中文", exact=True), pause_after=0.8)
        rec.click(locale_bar.get_by_text("RU", exact=True), pause_after=0.8)

    def upload_catalog(self) -> None:
        """Выбирает три файла из папки для демо и отправляет их на создание карточек."""
        page = self.page
        rec = self.rec
        files = sorted(str(p) for p in DEMO_FILES_DIR.glob("*") if p.suffix.lower() in {".docx", ".pdf"})
        assert len(files) == 3, f"Ожидались 3 файла для демо, найдено {len(files)}: {files}"
        zone = page.locator(".mp-dropzone")
        rec.hover(zone)
        with page.expect_file_chooser() as chooser_info:
            rec.click(zone, settle=0.14, pause_after=0.0)
        chooser_info.value.set_files(files)
        rec.pause(0.8)
        page.get_by_text(files[0].rsplit("/", 1)[-1], exact=True).first.wait_for(timeout=10000)
        rec.pause(0.3)
        # Показать список выбранных файлов, затем нажать «Создать карточки».
        rec.click(page.get_by_role("button", name="Создать карточки"), pause_after=0.1)

    def wait_cards_and_tools(self) -> None:
        """Ждёт появления карточек после обработки (с вырезкой статичного ожидания)."""
        page = self.page
        self.wait_cut(page.get_by_text("Товары из каталога", exact=True), timeout_ms=240000)
        self.rec.pause(0.6)

    def load_quality_summary(self) -> None:
        """Нажимает «Загрузить» в блоке «Сводка по обработке»."""
        page = self.page
        rec = self.rec
        heading = page.get_by_text("Сводка по обработке", exact=True)
        rec.scroll_to(heading, align=0.35)
        rec.pause(0.3)
        rec.click(page.locator("button.mp-quality-refresh-btn"), pause_after=0.9)

    def run_export(self) -> None:
        """Нажимает «Экспортировать» в блоке «Экспорт карточек»."""
        page = self.page
        rec = self.rec
        heading = page.get_by_text("Экспорт карточек", exact=True)
        rec.scroll_to(heading, align=0.35)
        rec.pause(0.25)
        rec.click(page.get_by_role("button", name="Экспортировать", exact=True), pause_after=1.0)

    def ensure_in_catalog(self) -> None:
        """Гарантирует, что открыт список карточек (а не detail какой-то карточки)."""
        page = self.page
        back = page.get_by_role("button", name=re.compile(r"Назад к списку"))
        if back.count() > 0 and page.locator(".mp-card-detail").count() > 0:
            self.rec.click(back, pause_after=0.5)
        page.locator(".mp-cards-grid").first.wait_for(state="visible", timeout=15000)

    def open_card(self, name_part: str) -> None:
        """Открывает карточку по фрагменту названия из списка «Товары из каталога»."""
        page = self.page
        rec = self.rec
        self.ensure_in_catalog()
        card = page.locator(".mp-cards-grid .mp-surface-clickable", has_text=re.compile(name_part, re.I)).first
        card.wait_for(state="visible", timeout=15000)
        rec.scroll_to(card, align=0.4)
        rec.pause(0.2)
        rec.click(card, pause_after=0.5)
        page.locator(".mp-card-detail").first.wait_for(state="visible", timeout=15000)

    def card_locales(self) -> None:
        """Переключает локали карточки по очереди: RU → EN → 中文 → RU, проматывая перевод."""
        page = self.page
        rec = self.rec
        seg = page.get_by_role("radiogroup", name="Язык карточки")
        title = page.locator("textarea[id^='card-title-']").first
        before = title.input_value()
        rec.click(seg.get_by_text("EN", exact=True), pause_after=0.0)
        self.wait_cut_until(
            lambda: bool(title.input_value()) and title.input_value() != before,
            timeout_s=60,
        )
        rec.pause(0.5)
        en_title = title.input_value()
        rec.click(seg.get_by_text("中文", exact=True), pause_after=0.0)
        self.wait_cut_until(
            lambda: bool(title.input_value()) and title.input_value() != en_title,
            timeout_s=60,
        )
        rec.pause(0.5)
        rec.click(seg.get_by_text("RU", exact=True), pause_after=0.8)

    def photo_lightbox(self) -> None:
        """Открывает главное фото в превью, пролистывает все и закрывает."""
        page = self.page
        rec = self.rec
        zone = page.locator(".mp-photo-zone[data-has-media='true']")
        rec.hover(zone)
        rec.click(zone, pause_after=0.5)
        lightbox = page.locator(".mp-photo-lightbox-root")
        lightbox.wait_for(state="visible")
        next_btn = lightbox.get_by_role("button", name="Следующее фото")
        thumbs = lightbox.locator(".mp-photo-lightbox-thumbs .mp-photo-thumb").count()
        for _ in range(max(thumbs, 1)):
            rec.click(next_btn, pause_after=0.35)
        rec.pause(0.2)
        rec.click(lightbox.get_by_role("button", name="Закрыть просмотр"), pause_after=0.5)

    def refresh_fx_and_ruble(self) -> None:
        """Обновляет курсы и меняет валюту цены на рубли."""
        page = self.page
        rec = self.rec
        refresh = page.get_by_role("button", name="Обновить курсы", exact=True)
        rec.scroll_to(refresh, align=0.5)
        rec.pause(0.25)
        rec.click(refresh, pause_after=1.4)
        currency = page.get_by_label("Валюта")
        rec.click(currency, pause_after=0.25)
        currency.select_option("RUB")
        page.keyboard.press("Escape")
        rec.pause(0.6)

    def regenerate_title(self) -> None:
        """Нажимает «Перегенерировать название» и ждёт обновления."""
        page = self.page
        rec = self.rec
        btn = page.get_by_role("button", name="Перегенерировать название")
        rec.scroll_to(btn, align=0.4)
        rec.pause(0.2)
        rec.click(btn, pause_after=0.1)
        notice = page.get_by_text("Поле перегенерировано", exact=True)
        self.wait_cut(notice, timeout_ms=120000)
        rec.pause(0.3)
        notice.wait_for(state="detached", timeout=10000)

    def edit_description_and_save(self) -> None:
        """Правит описание вручную и сохраняет изменения."""
        page = self.page
        rec = self.rec
        desc = page.locator("textarea[id^='card-description-']")
        rec.scroll_to(desc, align=0.5)
        rec.pause(0.2)
        rec.click(desc, settle=0.12, pause_after=0.0)
        page.keyboard.press("ControlOrMeta+a")
        rec.pause(0.15)
        page.keyboard.type(
            "Лёгкие кроссовки для города и тренировок: перфорированный верх дышит, "
            "мягкая амортизация в подошве, фиксация на шнуровке.",
            delay=28,
        )
        rec.pause(0.3)
        rec.click(page.get_by_role("button", name="Сохранить изменения"), pause_after=1.2)

    def scroll_to_bottom(self) -> None:
        """Плавно прокручивает страницу до конца."""
        page = self.page
        rec = self.rec
        for _ in range(40):
            info = page.evaluate(
                "() => ({y: window.scrollY,"
                " max: Math.max(0, document.documentElement.scrollHeight - window.innerHeight)})"
            )
            remaining = info["max"] - info["y"]
            if remaining <= 4:
                break
            rec._wheel_by(min(remaining, 600), step=24, wait=16)
            page.wait_for_timeout(60)
        rec.pause(0.5)

    def approve_card(self) -> None:
        """Нажимает «Одобрить карточку» на sticky-панели внизу."""
        page = self.page
        rec = self.rec
        rec.click(page.get_by_role("button", name="Одобрить карточку"), pause_after=1.1)

    def next_card(self) -> None:
        """Перелистывает на следующую карточку стрелкой."""
        page = self.page
        rec = self.rec
        rec.click(page.get_by_role("button", name="Следующая карточка"), pause_after=0.7)

    def next_card_until(self, name_part: str) -> None:
        """Перелистывает стрелкой, пока в поле названия не появится нужная карточка."""
        page = self.page
        rec = self.rec
        for _ in range(4):
            title = page.locator("textarea[id^='card-title-']").first.input_value()
            if name_part.lower() in title.lower():
                return
            rec.click(page.get_by_role("button", name="Следующая карточка"), pause_after=0.7)

    def scroll_to_top(self) -> None:
        """Плавно возвращает прокрутку к началу страницы."""
        rec = self.rec
        current_y = self.page.evaluate("() => window.scrollY")
        if current_y > 10:
            rec._wheel_by(current_y, step=24, wait=16)
        rec.pause(0.4)

    def reject_card(self) -> None:
        """Нажимает «Отклонить» на текущей карточке."""
        page = self.page
        rec = self.rec
        rec.click(page.get_by_role("button", name="Отклонить", exact=True), pause_after=1.1)

    def scroll_until_back_link_hidden(self) -> None:
        """Прокручивает вниз, пока кнопка «Назад к списку» не уедет за шапку."""
        page = self.page
        rec = self.rec
        back = page.get_by_role("button", name=re.compile(r"Назад к списку"))
        rec.scroll_to(back, align=0.2)
        rec.pause(0.2)
        header = page.locator(".mp-shell-header")
        header_bottom = header.bounding_box()["y"] + header.bounding_box()["height"]
        for _ in range(30):
            box = back.bounding_box()
            if box is None or box["y"] + box["height"] < header_bottom - 8:
                break
            rec._wheel_by(48, step=24, wait=16)
            page.wait_for_timeout(40)
        rec.pause(0.5)

    def regenerate_all(self) -> None:
        """Нажимает «Перегенерировать текст» (всю карточку) и ждёт результата."""
        page = self.page
        rec = self.rec
        btn = page.get_by_role("button", name="Перегенерировать текст", exact=True)
        rec.scroll_to(btn, align=0.45)
        rec.pause(0.25)
        rec.click(btn, pause_after=0.1)
        notice = page.get_by_text("Карточка перегенерирована", exact=True)
        self.wait_cut(notice, timeout_ms=120000)
        rec.pause(0.4)
        notice.wait_for(state="detached", timeout=10000)

    def open_history_first_version(self) -> None:
        """Открывает историю версий и раскрывает первую (самую раннюю) версию."""
        page = self.page
        rec = self.rec
        history = page.locator(".mp-versions-scroll")
        for _ in range(3):
            show_btn = page.get_by_role("button", name="Показать историю")
            if show_btn.count() > 0:
                rec.click(show_btn, pause_after=0.7)
            try:
                history.wait_for(state="visible", timeout=6000)
                break
            except Exception:
                page.wait_for_timeout(500)
        history.wait_for(state="visible", timeout=15000)
        toggles = history.locator(".mp-version-row-toggle")
        rec.click(toggles.last, pause_after=0.10)
        row = history.locator(".mp-version-item").last
        row.locator(".mp-version-details").wait_for(state="visible")
        # дождаться загрузки деталей версии (поля с diff)
        summary = row.locator(".mp-version-field-card")
        self.wait_cut(summary.first, timeout_ms=30000)
        rec.pause(0.4)

    def scroll_history_fields_and_restore(self) -> None:
        """Показывает все поля версии прокруткой, возвращается и применяет редактируемые."""
        page = self.page
        rec = self.rec
        history = page.locator(".mp-versions-scroll")
        restore = history.get_by_role("button", name="Применить редактируемые поля")
        rec.scroll_container_to_bottom(history)
        rec.pause(0.4)
        rec.scroll_container_to_element(history, restore)
        rec.pause(0.3)
        rec.click(restore, pause_after=1.1)
        rec.click(page.get_by_role("button", name="Скрыть историю"), pause_after=0.5)

    def open_source_preview(self) -> None:
        """Открывает блок «Источник», файл, листает предпросмотр до конца и закрывает."""
        page = self.page
        rec = self.rec
        source_toggle = page.get_by_role("button", name=re.compile(r"^Источник")).first
        rec.scroll_to(source_toggle, align=0.4)
        rec.pause(0.2)
        rec.click(source_toggle, pause_after=0.5)
        file_btn = page.locator("button", has_text=re.compile(r"\.docx|\.pdf", re.IGNORECASE)).first
        rec.click(file_btn, pause_after=0.8)
        dialog = page.get_by_role("dialog")
        dialog.wait_for(state="visible")
        rec.pause(0.4)
        viewport = dialog.locator(".mantine-ScrollArea-viewport").first
        rec.scroll_container_to_bottom(viewport, step=80, wait=14)
        rec.pause(0.4)
        rec.click(dialog.locator(".mantine-Modal-close"), pause_after=0.5)

    def back_to_catalog(self) -> None:
        """Возвращается к списку карточек кнопкой «Назад к списку»."""
        page = self.page
        rec = self.rec
        rec.click(page.get_by_role("button", name=re.compile(r"Назад к списку")), pause_after=0.6)
        page.locator(".mp-cards-grid").first.wait_for(state="visible", timeout=15000)

    def open_other_card_and_close(self) -> None:
        """Открывает другую карточку (стол) и закрывает её."""
        self.open_card("стол")
        self.rec.pause(0.4)
        self.back_to_catalog()

    def open_media_move_and_scroll(self) -> None:
        """Открывает селектор «Фото для переноса», листает страницу вниз, закрывает."""
        page = self.page
        rec = self.rec
        self.open_card("кроссовки")
        rec.pause(0.4)
        select = page.get_by_label("Фото для переноса").first
        rec.scroll_to(select, align=0.5)
        rec.pause(0.25)
        rec.click(select, pause_after=0.5)
        rec.scroll_amount(160, step=24, wait=16)
        rec.pause(0.3)
        page.keyboard.press("Escape")
        rec.pause(0.4)
        self.back_to_catalog()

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
        with page.context.expect_page() as new_page_info:
            rec.click(open_link, pause_after=0.0)
        shop_page = new_page_info.value
        shop_page.wait_for_load_state("domcontentloaded")
        time.sleep(3.0)
        shop_page.close()
        rec.pause(0.6)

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


def main() -> None:
    """Записывает полный демо-скрипкаст и сохраняет его в docs/assets/demo.mp4."""
    assets = cursor_assets()
    init_cursor_script = f"({CURSOR_LAYER_JS})({json.dumps(assets)});"

    tmp_dir = Path(tempfile.mkdtemp(prefix="mpa-demo-"))
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context(
                viewport=VIEWPORT,
                color_scheme="dark",
                record_video_dir=str(tmp_dir),
                record_video_size=VIEWPORT,
            )
            context.add_init_script(init_cursor_script)
            page = context.new_page()
            recording_started = time.monotonic()
            rec = Recorder(page)
            created_jobs: list[str] = []

            def _capture_job(response) -> None:
                try:
                    if response.request.method == "POST" and response.url.endswith("/api/v1/jobs"):
                        created_jobs.append(response.json()["id"])
                except Exception:
                    pass

            page.on("response", _capture_job)

            page.goto(BASE_URL, wait_until="networkidle")
            page.locator(".mp-dropzone").wait_for(timeout=30000)
            page.get_by_role("button", name="Создать карточки").wait_for(timeout=30000)
            page.mouse.move(VIEWPORT["width"] * 0.5, VIEWPORT["height"] * 0.5)
            rec.pos = Point(VIEWPORT["width"] * 0.5, VIEWPORT["height"] * 0.5)
            page.wait_for_timeout(150)
            trim_start = max(0.0, time.monotonic() - recording_started)

            runner = DemoRunner(page, rec, recording_started)
            runner.job_source = created_jobs

            runner.step("themes")
            runner.intro_themes()
            runner.step("ui locale")
            runner.switch_ui_locale()
            runner.step("upload catalog")
            runner.upload_catalog()
            runner.step("wait cards")
            runner.wait_cards_and_tools()
            runner.step("quality summary")
            runner.load_quality_summary()
            runner.step("export")
            runner.run_export()

            runner.step("open shoes")
            runner.open_card("кроссовки")
            runner.step("card locales")
            runner.card_locales()
            runner.step("lightbox")
            runner.photo_lightbox()
            runner.step("fx + ruble")
            runner.refresh_fx_and_ruble()
            runner.step("regen title")
            runner.regenerate_title()
            runner.step("edit desc + save")
            runner.edit_description_and_save()
            runner.step("scroll bottom + approve")
            runner.scroll_to_bottom()
            runner.approve_card()

            runner.step("next to desk")
            runner.next_card_until("стол")
            runner.step("scroll top + reject")
            runner.scroll_to_top()
            runner.reject_card()

            runner.step("next to laptop")
            runner.next_card_until("ноутбук")
            runner.step("scroll until back link hidden")
            runner.scroll_until_back_link_hidden()
            runner.step("regenerate all")
            runner.regenerate_all()
            runner.step("history first version")
            runner.open_history_first_version()
            runner.step("history fields + restore")
            runner.scroll_history_fields_and_restore()
            runner.step("source preview")
            runner.open_source_preview()
            runner.step("back to catalog")
            runner.back_to_catalog()

            runner.step("other card")
            runner.open_other_card_and_close()
            runner.step("media move")
            runner.open_media_move_and_scroll()

            # Возврат к ноутбуку и одобрение
            runner.step("laptop approve + publish")
            runner.open_card("ноутбук")
            runner.scroll_to_bottom()
            runner.approve_card()
            runner.check_readiness_and_publish()

            runner.step("dashboard")
            runner.dashboard_flow()
            runner.step("pipeline + wizard")
            runner.pipeline_tab_and_open_wizard()

            video = page.video
            context.close()
            browser.close()
            assert video is not None
            webm_path = Path(video.path())

        runner.step(f"recorded; cuts={len(runner.cuts)}")
        convert_webm_to_mp4(webm_path, OUTPUT_MP4, trim_start=trim_start, cuts=runner.cuts)
        print(f"Saved screencast to {OUTPUT_MP4} ({OUTPUT_MP4.stat().st_size} bytes)")
        job_id = runner.job_source[0] if runner.job_source else None
        print(f"Created job: {job_id}, listings: {runner.listing_ids}")
        if os.environ.get("MPA_DEMO_CLEANUP") == "1" and job_id:
            cleanup_demo_run(job_id, runner.listing_ids)
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


if __name__ == "__main__":
    main()
