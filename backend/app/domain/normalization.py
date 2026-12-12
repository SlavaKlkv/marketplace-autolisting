"""Нормализация названий, кодов моделей, GTIN, валют и денежных сумм."""

from decimal import Decimal, InvalidOperation
import re
import unicodedata

_WHITESPACE_RE = re.compile(r"\s+")
_DASHES_RE = re.compile(r"[\u2010-\u2015\u2212_/\\\s-]+")
_NUMBER_RE = re.compile(r"[-+]?\d[\d\s.,]*")

# Минимальный справочник ISO 4217, достаточный для каталогов MVP
ISO_4217_CODES: frozenset[str] = frozenset(
    {"RUB", "USD", "EUR", "CNY", "GBP", "JPY", "KZT", "BYN", "UAH", "TRY", "CHF", "PLN", "CZK", "AED", "INR", "KRW"}
)

# Валюты цены в редакторе и статическом FX-фолбэке: локали (RUB/USD/CNY) + факты каталогов (EUR/KZT)
SUPPORTED_PRICE_CURRENCIES: tuple[str, ...] = ("RUB", "USD", "CNY", "EUR", "KZT")

# Однозначные обозначения валют; «$» и «¥» трактуются по умолчанию как USD и CNY
_CURRENCY_ALIASES: dict[str, str] = {
    "₽": "RUB",
    "РУБ": "RUB",
    "РУБ.": "RUB",
    "Р.": "RUB",
    "€": "EUR",
    "$": "USD",
    "£": "GBP",
    "¥": "CNY",
    "元": "CNY",
    "￥": "CNY",
    "₸": "KZT",
    "₴": "UAH",
}


def normalize_title(value: str | None) -> str:
    """Приводит название к NFKC, нижнему регистру и единичным пробелам; None даёт пустую строку."""
    if not value:
        return ""
    text = unicodedata.normalize("NFKC", value).casefold()
    return _WHITESPACE_RE.sub(" ", text).strip()


def normalize_model_code(value: str | None) -> str | None:
    """Нормализует код модели: NFKC, верхний регистр, единый дефис; пустой код даёт None."""
    if not value:
        return None
    text = unicodedata.normalize("NFKC", value).upper().strip()
    text = _DASHES_RE.sub("-", text).strip("-")
    return text or None


def gtin_checksum_valid(digits: str) -> bool:
    """Проверяет контрольную цифру GTIN-8/GTIN-13 (веса 3 и 1 справа налево)."""
    if len(digits) not in (8, 13) or not digits.isdigit():
        return False
    body, check = digits[:-1], int(digits[-1])
    total = sum(int(ch) * (3 if idx % 2 == 0 else 1) for idx, ch in enumerate(reversed(body)))
    return (10 - total % 10) % 10 == check


def normalize_gtin(value: str | None) -> str | None:
    """Возвращает валидный GTIN-8/13 (пробелы и дефисы допускаются) либо None при ошибке."""
    if not value:
        return None
    text = unicodedata.normalize("NFKC", value)
    cleaned = re.sub(r"[\s-]", "", text)
    if not cleaned.isascii() or not cleaned.isdigit():
        return None
    return cleaned if gtin_checksum_valid(cleaned) else None


def normalize_currency(value: str | None) -> str | None:
    """Приводит код/символ валюты к ISO 4217 в верхнем регистре; неизвестное значение даёт None."""
    if not value:
        return None
    text = unicodedata.normalize("NFKC", value).strip().upper()
    alias = _CURRENCY_ALIASES.get(text)
    if alias:
        return alias
    return text if text in ISO_4217_CODES else None


def parse_decimal_amount(value: str | int | float | Decimal | None) -> Decimal | None:
    """Разбирает денежную сумму из строки с разными разделителями; невалидное или отрицательное даёт None."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, Decimal):
        return value if value.is_finite() and value >= 0 else None
    if isinstance(value, int | float):
        return parse_decimal_amount(str(value))
    match = _NUMBER_RE.search(unicodedata.normalize("NFKC", value))
    if match is None:
        return None
    token = re.sub(r"\s", "", match.group(0))
    if token.startswith(("-", "+")):
        if token[0] == "-":
            return None
        token = token[1:]
    token = token.rstrip(".,")
    normalized = _normalize_separators(token)
    try:
        amount = Decimal(normalized)
    except InvalidOperation:
        return None
    return amount if amount.is_finite() else None


def _normalize_separators(token: str) -> str:
    """Определяет десятичный разделитель и убирает разделители тысяч."""
    has_dot, has_comma = "." in token, "," in token
    if has_dot and has_comma:
        decimal_sep = "." if token.rfind(".") > token.rfind(",") else ","
        thousands_sep = "," if decimal_sep == "." else "."
        return token.replace(thousands_sep, "").replace(decimal_sep, ".")
    sep = "." if has_dot else "," if has_comma else ""
    if not sep:
        return token
    parts = token.split(sep)
    if len(parts) > 2:
        # Несколько одинаковых разделителей — это разделители тысяч
        return "".join(parts)
    head, tail = parts
    if len(tail) == 3 and head not in ("0", "") and len(head) <= 3:
        # «1,234» / «1.234» трактуем как тысячи
        return head + tail
    return f"{head}.{tail}"
