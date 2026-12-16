"""Нормализация названий, кодов моделей, GTIN, валют и денежных сумм."""

from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
import re
import unicodedata

_WHITESPACE_RE = re.compile(r"\s+")
_DASHES_RE = re.compile(r"[\u2010-\u2015\u2212_/\\\s-]+")
_NUMBER_RE = re.compile(r"[-+]?\d[\d\s.,]*")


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


def minor_units_for_currency(currency: str | None) -> int:
    """Число знаков после запятой для валюты из справочника (неизвестная валюта → 2)."""
    from app.services.currency_catalog import get_currency_catalog

    code = (currency or "").strip().upper()
    return get_currency_catalog().minor_units(code) if code else 2


def format_money_amount(amount: Decimal, currency: str | None) -> str:
    """Форматирует сумму с числом знаков после запятой по валюте (без лишних нулей).

    RUB/USD → 100000 или 100000.5; JPY/KRW → целое; неизвестная валюта → до 2 знаков.
    """
    digits = minor_units_for_currency(currency)
    quantum = Decimal(1).scaleb(-digits)
    rounded = amount.quantize(quantum, rounding=ROUND_HALF_UP)
    text = format(rounded, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text or "0"


def normalize_currency(value: str | None) -> str | None:
    """Приводит код/символ валюты к ISO 4217 по справочнику; неизвестное значение даёт None."""
    if not value:
        return None
    text = unicodedata.normalize("NFKC", value).strip().upper()
    from app.services.currency_catalog import get_currency_catalog

    catalog = get_currency_catalog()
    alias = catalog.aliases_map().get(text)
    if alias:
        return alias
    return text if catalog.is_known(text) else None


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
