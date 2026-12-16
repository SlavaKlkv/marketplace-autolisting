"""Определение языка текста."""

from __future__ import annotations

from app.schemas.enums import SupportedLocale
from app.services.localization.constants import _CJK_RE, _CYRILLIC_RE


def detect_language(text: str) -> str:
    """Грубое определение языка источника: CJK → zh-CN, кириллица → ru, иначе en."""
    if _CJK_RE.search(text):
        return SupportedLocale.ZH_CN.value
    if _CYRILLIC_RE.search(text):
        return SupportedLocale.RU.value
    return SupportedLocale.EN.value
