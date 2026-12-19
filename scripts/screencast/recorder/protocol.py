"""Типовая база миксинов `Recorder`: общие атрибуты и методы курсора/скролла."""

from __future__ import annotations

from typing import TYPE_CHECKING

from playwright.sync_api import Locator, Page  # pyright: ignore[reportMissingImports]

if TYPE_CHECKING:
    from .cursor import Point


class RecorderHost:
    """Декларация хоста: атрибуты и методы, которые миксины ожидают от `Recorder`."""

    page: Page
    pos: Point

    def pause(self, seconds: float) -> None:
        raise NotImplementedError

    def move_to(self, x: float, y: float, duration: float = 0.18) -> None:
        raise NotImplementedError

    def scroll_to(self, locator: Locator, align: float = 0.5, tolerance: float = 24) -> None:
        raise NotImplementedError

    def scroll_by(self, delta: float, duration: float | None = None) -> None:
        raise NotImplementedError

    def click(
        self,
        locator: Locator,
        duration: float = 0.18,
        settle: float = 0.12,
        pause_after: float = 0.18,
    ) -> None:
        raise NotImplementedError


class TypedMixin(RecorderHost):
    """База миксинов: наследует декларации `RecorderHost` для статических проверок.

    В `Recorder` выстраивается MRO: миксины идут раньше `RecorderHost`, поэтому
    реальные реализации методов курсора/скролла из других миксинов имеют приоритет.
    """
