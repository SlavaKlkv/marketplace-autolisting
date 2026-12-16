"""Классификация входящего текста чата: товар / сомнение / шум / правка / роль поля."""

from __future__ import annotations

from enum import StrEnum
import re

from app.channels.chat_field_hints import is_bare_number_token

_PRICE_RE = re.compile(
    r"(?:(?:usd|eur|rub|₽|\$|€|yuan|cny|руб\.?)\s*\d[\d\s.,]*|"
    r"\d[\d\s.,]*\s*(?:usd|eur|rub|₽|\$|€|yuan|cny|руб\.?|р\.?)|"
    r"(?:цена|price|стоимость)\s*[:#\-]?\s*\d[\d\s.,]*)",
    re.IGNORECASE,
)
_SKU_RE = re.compile(r"\b(?:sku|артикул|model|модель|код)\b\s*[:#]?\s*[\w\-./]+", re.IGNORECASE)
_PRODUCT_HINT_RE = re.compile(
    r"\b(?:товар|прода[её]м|наличие|габарит|материал|цвет|бренд|цена|прайс)\b",
    re.IGNORECASE,
)
_HELP_RE = re.compile(r"^(?:help|помощь|\?|/help)\b", re.IGNORECASE)
_NOISE_RE = re.compile(
    r"^(?:прив(?:ет)?|здравств(?:уй(?:те)?)?|hello|hi|ок|окей|thanks|спасибо|👍|🙏|😂|🙂)\s*[!.]*$",
    re.IGNORECASE,
)


class TextIntent(StrEnum):
    """Классы намерений для текстового входа."""

    PRODUCT_LISTING = "product_listing"
    AMBIGUOUS = "ambiguous"
    FIELD_ROLE = "field_role"
    NOISE = "noise"
    HELP = "help"
    CARD_EDIT_FREEFORM = "card_edit_freeform"
    COMMAND = "command"


def classify_text(text: str, *, has_active_card: bool = False) -> TextIntent:
    """Правила без LLM: явный товар, роль поля, шум, помощь; иначе ambiguous или правка."""
    cleaned = (text or "").strip()
    if not cleaned:
        return TextIntent.NOISE
    if cleaned.startswith("/"):
        return TextIntent.COMMAND
    if _HELP_RE.match(cleaned):
        return TextIntent.HELP
    if _NOISE_RE.match(cleaned):
        return TextIntent.NOISE

    # Голое число: цена или артикул — общая ветка уточнения (текст и caption).
    if is_bare_number_token(cleaned):
        return TextIntent.FIELD_ROLE

    score = 0
    if _PRICE_RE.search(cleaned):
        score += 2
    if _SKU_RE.search(cleaned):
        score += 2
    if _PRODUCT_HINT_RE.search(cleaned):
        score += 1
    if len(cleaned) >= 80:
        score += 1
    if cleaned.count("\n") >= 2:
        score += 1

    if score >= 3:
        return TextIntent.PRODUCT_LISTING
    if score >= 1:
        return TextIntent.AMBIGUOUS
    if has_active_card and len(cleaned) >= 8:
        return TextIntent.CARD_EDIT_FREEFORM
    if len(cleaned) >= 40:
        return TextIntent.AMBIGUOUS
    return TextIntent.NOISE
