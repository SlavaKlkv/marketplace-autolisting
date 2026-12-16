"""Тесты нормализации названий, кодов, GTIN, валют и сумм."""

from decimal import Decimal

import pytest

from app.domain.normalization import (
    format_money_amount,
    gtin_checksum_valid,
    normalize_currency,
    normalize_gtin,
    normalize_model_code,
    normalize_title,
    parse_decimal_amount,
)


def test_normalize_title() -> None:
    assert normalize_title("  Ｄｏｒｗｉｎ   Смеситель\tХРОМ ") == "dorwin смеситель хром"
    assert normalize_title(None) == ""
    assert normalize_title("") == ""


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("ab 12/x_y", "AB-12-X-Y"),
        (" ab–12 ", "AB-12"),
        ("-ab-", "AB"),
        ("   ", None),
        ("---", None),
        (None, None),
        ("", None),
    ],
)
def test_normalize_model_code(raw: str | None, expected: str | None) -> None:
    assert normalize_model_code(raw) == expected


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("4006381333931", "4006381333931"),
        ("4006 3813-33931", "4006381333931"),
        ("96385074", "96385074"),
        ("4006381333932", None),  # неверная контрольная цифра
        ("12345", None),  # неверная длина
        ("40063813339ab", None),
        ("４００６３８１３３３９３１", "4006381333931"),  # полноширинные цифры → NFKC
        ("٤٠٠٦٣٨١٣٣٣٩٣١", None),  # арабо-индийские цифры не ASCII
        ("", None),
        (None, None),
    ],
)
def test_normalize_gtin(raw: str | None, expected: str | None) -> None:
    assert normalize_gtin(raw) == expected


def test_gtin_checksum_rejects_non_digits_and_length() -> None:
    assert not gtin_checksum_valid("abcdefgh")
    assert not gtin_checksum_valid("123")
    assert gtin_checksum_valid("96385074")


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("usd", "USD"),
        (" eur ", "EUR"),
        ("₽", "RUB"),
        ("руб.", "RUB"),
        ("$", "USD"),
        ("XXX", None),
        ("", None),
        (None, None),
    ],
)
def test_normalize_currency(raw: str | None, expected: str | None) -> None:
    assert normalize_currency(raw) == expected


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("1 234,56", "1234.56"),
        ("1\u00a0234,56 ₽", "1234.56"),
        ("1,234.56", "1234.56"),
        ("1.234,56", "1234.56"),
        ("1,234", "1234"),
        ("1.234", "1234"),
        ("0,123", "0.123"),
        ("12,5", "12.5"),
        ("12.50", "12.50"),
        ("1,234,567", "1234567"),
        ("+15", "15"),
        ("199", "199"),
        ("от 1 500 руб.", "1500"),
        ("15.", "15"),
        (12, "12"),
        (12.5, "12.5"),
        (Decimal("3.10"), "3.10"),
    ],
)
def test_parse_decimal_amount_valid(raw: object, expected: str) -> None:
    assert parse_decimal_amount(raw) == Decimal(expected)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "raw",
    ["", "abc", "-5", None, True, Decimal("-1"), Decimal("NaN"), float("nan"), "1.2.3,4.5.6.7e", "."],
)
def test_parse_decimal_amount_invalid(raw: object) -> None:
    assert parse_decimal_amount(raw) is None  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("amount", "currency", "expected"),
    [
        (Decimal("100000.000000"), "RUB", "100000"),
        (Decimal("100000.500000"), "RUB", "100000.5"),
        (Decimal("999.90"), "USD", "999.9"),
        (Decimal("0.10"), "EUR", "0.1"),
        (Decimal("1500.000000"), "JPY", "1500"),
        (Decimal("1500.56"), "JPY", "1501"),
        (Decimal("1500.000000"), "KRW", "1500"),
        (Decimal("10.500000"), "XXX", "10.5"),
        (Decimal("0.00"), "RUB", "0"),
    ],
)
def test_format_money_amount_uses_currency_minor_units(amount: Decimal, currency: str, expected: str) -> None:
    assert format_money_amount(amount, currency) == expected
