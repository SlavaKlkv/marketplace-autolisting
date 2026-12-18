"""Базовый раннер сценария: время, шаги и вырезка статичных ожиданий."""

from __future__ import annotations

import time

from playwright.sync_api import Locator, Page  # pyright: ignore[reportMissingImports]

from .recorder import Recorder


class RunnerCore:
    """Общее состояние прогона и `wait_cut` для миксинов шагов."""

    def __init__(self, page: Page, rec: Recorder, recording_started: float) -> None:
        self.page = page
        self.rec = rec
        self.recording_started = recording_started
        self.cuts: list[tuple[float, float]] = []
        self.job_id: str | None = None
        self.job_source: list[str] = []
        self.listing_ids: list[str] = []
        self.expected_cards: int = 3

    def now(self) -> float:
        """Секунды от старта записи (для вырезания статичных интервалов)."""
        return time.monotonic() - self.recording_started

    def step(self, title: str) -> None:
        """Печатает шаг сценария в консоль для отладки прогона."""
        print(f"[{self.now():6.1f}s] {title}", flush=True)

    def wait_cut(
        self,
        locator: Locator,
        state: str = "visible",
        timeout_ms: int = 180000,
        pre_pause: float = 1.2,
    ) -> None:
        """Дожидается элемента, вырезая статическое ожидание.

        `pre_pause` — сколько показать текущее состояние страницы до начала вырезки
        (живой отклик после клика); `0` — вырезать ожидание сразу.
        """
        if pre_pause > 0:
            self.rec.pause(pre_pause)
        cut_start = self.now()
        locator.first.wait_for(state=state, timeout=timeout_ms)
        cut_end = self.now()
        if cut_end - cut_start > 0.25:
            self.cuts.append((cut_start, cut_end))

    def wait_cut_until(self, predicate, timeout_s: float = 180.0, pre_pause: float = 2.0) -> None:
        """Дожидается выполнения предиката (True), вырезая статическое ожидание."""
        if pre_pause > 0:
            self.rec.pause(pre_pause)
        cut_start = self.now()
        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            if predicate():
                break
            self.page.wait_for_timeout(150)
        cut_end = self.now()
        if cut_end - cut_start > 0.25:
            self.cuts.append((cut_start, cut_end))
