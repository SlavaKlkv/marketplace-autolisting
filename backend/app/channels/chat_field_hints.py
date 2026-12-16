"""Разбор текста чата (caption/сообщение) в подсказки полей карточки."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from enum import StrEnum
import re
from typing import Any

from app.domain.normalization import format_money_amount, normalize_currency, parse_decimal_amount

_BARE_NUMBER_RE = re.compile(r"^\d{2,9}(?:[.,]\d{1,2})?$")


def is_bare_number_token(text: str | None) -> bool:
    """True для короткого числа вроде «23000» без подписи цены/артикула."""
    cleaned = " ".join((text or "").split()).strip()
    return bool(cleaned) and _BARE_NUMBER_RE.fullmatch(cleaned) is not None


_PRICE_LABELED_RE = re.compile(
    r"(?:^|\b)(?:цена|price|стоимость|cost)\s*[:#\-]?\s*"
    r"(?P<amount>\d[\d\s.,]*)"
    r"(?:\s*(?P<currency>usd|eur|rub|₽|\$|€|yuan|cny|руб\.?|р\.?))?",
    re.IGNORECASE,
)
_PRICE_CURRENCY_RE = re.compile(
    r"(?:(?:usd|eur|rub|₽|\$|€|yuan|cny|руб\.?)\s*(?P<a1>\d[\d\s.,]*))"
    r"|(?:(?P<a2>\d[\d\s.,]*)\s*(?:usd|eur|rub|₽|\$|€|yuan|cny|руб\.?|р\.?))",
    re.IGNORECASE,
)
_SKU_LABELED_RE = re.compile(
    r"(?:^|\b)(?:sku|артикул|model|модель|код)\s*[:#\-]?\s*(?P<code>[\w\-./]+)",
    re.IGNORECASE,
)
_PRODUCT_HINT_RE = re.compile(
    r"\b(?:товар|прода[её]м|наличие|габарит|материал|цвет|бренд|описание)\b",
    re.IGNORECASE,
)


class CaptionDisposition(StrEnum):
    """Как обработать caption/текст относительно полей карточки."""

    APPLY_HINTS = "apply_hints"
    CLARIFY_FIELD_ROLE = "clarify_field_role"
    CLARIFY_PRODUCT_LISTING = "clarify_product_listing"
    PRODUCT_LISTING = "product_listing"
    IGNORE = "ignore"


@dataclass(frozen=True, slots=True)
class ChatFieldHints:
    """Подсказки полей, извлечённые из текста пользователя."""

    price_amount: str | None = None
    currency: str | None = None
    sku: str | None = None
    title: str | None = None
    description: str | None = None

    def is_empty(self) -> bool:
        return not any((self.price_amount, self.sku, self.title, self.description))

    def to_snapshot(self) -> dict[str, Any]:
        return {k: v for k, v in asdict(self).items() if v is not None}


@dataclass(frozen=True, slots=True)
class CaptionPlan:
    """План обработки caption/текста: применить / уточнить / игнор."""

    disposition: CaptionDisposition
    hints: ChatFieldHints
    raw_text: str
    ambiguous_token: str | None = None


def plan_caption_text(text: str | None, *, default_currency: str = "RUB") -> CaptionPlan:
    """Строит план: явные поля, сомнение цена/SKU или путь как у текстового товара."""
    cleaned = " ".join((text or "").split()).strip()
    if not cleaned:
        return CaptionPlan(CaptionDisposition.IGNORE, ChatFieldHints(), "")

    if _BARE_NUMBER_RE.fullmatch(cleaned):
        return CaptionPlan(
            CaptionDisposition.CLARIFY_FIELD_ROLE,
            ChatFieldHints(),
            cleaned,
            ambiguous_token=cleaned,
        )

    hints = _extract_labeled_hints(cleaned, default_currency=default_currency)
    if not hints.is_empty():
        # Явные поля (цена/артикул/…) — сразу в карточку, без «это описание товара?».
        leftover = _strip_known_field_spans(cleaned)
        if leftover and len(leftover) >= 40:
            hints = ChatFieldHints(
                price_amount=hints.price_amount,
                currency=hints.currency,
                sku=hints.sku,
                title=hints.title,
                description=leftover,
            )
        return CaptionPlan(CaptionDisposition.APPLY_HINTS, hints, cleaned)

    # Дальше — как classify_text для текстового товара, без ломки product_listing.
    score = 0
    if _PRODUCT_HINT_RE.search(cleaned):
        score += 1
    if len(cleaned) >= 80:
        score += 1
    if cleaned.count("\n") >= 2:
        score += 1
    if score >= 3:
        return CaptionPlan(
            CaptionDisposition.PRODUCT_LISTING,
            ChatFieldHints(description=cleaned),
            cleaned,
        )
    if score >= 1 or len(cleaned) >= 40:
        return CaptionPlan(
            CaptionDisposition.CLARIFY_PRODUCT_LISTING,
            ChatFieldHints(description=cleaned),
            cleaned,
        )
    if len(cleaned) >= 12:
        # Короткая подпись к фото — как описание/заголовок товара.
        return CaptionPlan(
            CaptionDisposition.APPLY_HINTS,
            ChatFieldHints(description=cleaned),
            cleaned,
        )
    return CaptionPlan(CaptionDisposition.IGNORE, ChatFieldHints(), cleaned)


def hints_from_snapshot(raw: Any) -> ChatFieldHints | None:
    """Восстанавливает подсказки из settings_snapshot."""
    if not isinstance(raw, dict):
        return None
    price_amount = raw.get("price_amount")
    currency = raw.get("currency")
    sku = raw.get("sku")
    title = raw.get("title")
    description = raw.get("description")
    hints = ChatFieldHints(
        price_amount=str(price_amount).strip() if price_amount is not None else None,
        currency=str(currency).strip() if currency is not None else None,
        sku=str(sku).strip() if sku is not None else None,
        title=str(title).strip() if title is not None else None,
        description=str(description).strip() if description is not None else None,
    )
    return None if hints.is_empty() else hints


def hints_for_field_role(
    *,
    role: str,
    token: str,
    default_currency: str = "RUB",
) -> ChatFieldHints | None:
    """Собирает подсказки после ответа «цена / артикул / не учитывать»."""
    cleaned = " ".join(token.split()).strip()
    if not cleaned:
        return None
    if role == "price":
        amount = parse_decimal_amount(cleaned)
        if amount is None:
            return None
        currency = normalize_currency(default_currency) or "RUB"
        return ChatFieldHints(price_amount=format_money_amount(amount, currency), currency=currency)
    if role == "sku":
        return ChatFieldHints(sku=cleaned[:120])
    return None


def merge_hint_snapshots(*parts: dict[str, Any] | None) -> dict[str, Any]:
    """Сливает словари подсказок; поздние значения перекрывают ранние."""
    out: dict[str, Any] = {}
    for part in parts:
        if isinstance(part, dict):
            out.update({k: v for k, v in part.items() if v is not None})
    return out


def _extract_labeled_hints(text: str, *, default_currency: str) -> ChatFieldHints:
    price_amount: str | None = None
    currency: str | None = None
    sku: str | None = None

    labeled = _PRICE_LABELED_RE.search(text)
    if labeled is not None:
        amount = parse_decimal_amount(labeled.group("amount"))
        if amount is not None:
            raw_cur = labeled.group("currency")
            currency = normalize_currency(raw_cur) if raw_cur else normalize_currency(default_currency)
            price_amount = format_money_amount(amount, currency)

    if price_amount is None:
        cur_match = _PRICE_CURRENCY_RE.search(text)
        if cur_match is not None:
            raw_amount = cur_match.group("a1") or cur_match.group("a2")
            amount = parse_decimal_amount(raw_amount)
            if amount is not None:
                remainder = cur_match.group(0)
                for token in re.findall(r"[A-Za-zА-Яа-я₽$€]+", remainder):
                    currency = normalize_currency(token)
                    if currency:
                        break
                if currency is None:
                    currency = normalize_currency(default_currency)
                price_amount = format_money_amount(amount, currency)

    sku_match = _SKU_LABELED_RE.search(text)
    if sku_match is not None:
        sku = sku_match.group("code").strip()[:120] or None

    return ChatFieldHints(price_amount=price_amount, currency=currency, sku=sku)


def _strip_known_field_spans(text: str) -> str:
    """Убирает распознанные фрагменты цены/SKU, чтобы остаток можно было взять как описание."""
    cleaned = _PRICE_LABELED_RE.sub(" ", text)
    cleaned = _PRICE_CURRENCY_RE.sub(" ", cleaned)
    cleaned = _SKU_LABELED_RE.sub(" ", cleaned)
    return " ".join(cleaned.split()).strip()
