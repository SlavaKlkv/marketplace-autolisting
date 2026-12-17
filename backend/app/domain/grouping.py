"""Группировка строк таблицы в товары/варианты и поиск конфликтов (без молчаливого схлопывания)."""

from collections import defaultdict
from typing import Any

from app.domain.identity import enrich_row_identity
from app.domain.normalization import (
    normalize_currency,
    normalize_gtin,
    normalize_model_code,
    normalize_title,
    parse_decimal_amount,
)

_IDENTITY_FIELDS = ("model_code", "title", "gtin", "source_product_code")
_VARIANT_FIELDS = (
    "source_product_code",
    "gtin",
    "title",
    "price",
    "currency",
    "price_qualifier",
    "price_basis",
)
# Служебные ключи пайплайна (роли листов и т.п.) — не товарные характеристики.
_INTERNAL_ROW_KEYS: frozenset[str] = frozenset({"sheet_role_hint"})


def _blank(value: Any) -> bool:
    """Пустое значение: None или строка из пробелов."""
    return value is None or (isinstance(value, str) and not value.strip())


def _is_product_attribute_key(key: str) -> bool:
    """True для ключей, которые можно показывать/хранить как атрибуты товара."""
    return not key.startswith("_") and key not in _INTERNAL_ROW_KEYS


def _product_key(
    model: str | None,
    gtin: str | None,
    title_norm: str,
    index: int,
    *,
    source_product_code: str | None = None,
) -> str:
    """Строит ключ товара: модель → SKU поставщика → GTIN → название → номер строки."""
    if model:
        return f"model:{model}"
    code = None if source_product_code is None else str(source_product_code).strip()
    if code:
        return f"sku:{code.casefold()}"
    if gtin:
        return f"gtin:{gtin}"
    if title_norm:
        return f"title:{title_norm}"
    return f"row:{index}"


def _row_attributes(row: dict[str, Any]) -> dict[str, Any]:
    """Возвращает непустые атрибуты строки: явный `attributes` и неизвестные колонки."""
    known = set(_VARIANT_FIELDS) | {"model_code", "attributes"}
    attrs: dict[str, Any] = {}
    explicit = row.get("attributes")
    if isinstance(explicit, dict):
        attrs.update({k: v for k, v in explicit.items() if _is_product_attribute_key(k) and not _blank(v)})
    attrs.update({k: v for k, v in row.items() if k not in known and _is_product_attribute_key(k) and not _blank(v)})
    return attrs


def _build_variant(index: int, row: dict[str, Any], gtin: str | None) -> dict[str, Any]:
    """Формирует вариант из строки; невалидные значения сохраняются в `issues`, а не теряются."""
    issues: list[dict[str, Any]] = []
    if not _blank(row.get("gtin")) and gtin is None:
        issues.append({"type": "INVALID_GTIN", "raw": row.get("gtin")})
    amount = parse_decimal_amount(row.get("price")) if not _blank(row.get("price")) else None
    if not _blank(row.get("price")) and amount is None:
        issues.append({"type": "INVALID_PRICE", "raw": row.get("price")})
    currency = normalize_currency(row.get("currency")) if not _blank(row.get("currency")) else None
    if not _blank(row.get("currency")) and currency is None:
        issues.append({"type": "INVALID_CURRENCY", "raw": row.get("currency")})
    code = row.get("source_product_code")
    return {
        "row_index": index,
        "source_product_code": None if _blank(code) else str(code).strip(),
        "gtin": gtin,
        "title_raw": None if _blank(row.get("title")) else str(row["title"]).strip(),
        "price_amount": amount,
        "price_currency": currency,
        "price_qualifier": row.get("price_qualifier") or None,
        "price_basis": row.get("price_basis") or None,
        "attributes": _row_attributes(row),
        "issues": issues,
    }


def group_table_rows_into_products(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Группирует строки таблицы в товары; строки одной модели становятся вариантами.

    Строка без идентифицирующих полей считается продолжением предыдущей (объединённые
    ячейки) и дополняет её атрибуты; при расхождении значения сохраняется конфликт.
    """
    products: dict[str, dict[str, Any]] = {}
    last_key: str | None = None
    for index, row in enumerate(rows):
        if all(_blank(v) for v in row.values()):
            continue
        enrich_row_identity(row)
        model = normalize_model_code(row.get("model_code"))
        gtin = normalize_gtin(row.get("gtin"))
        title_norm = normalize_title(row.get("title"))
        source_code = None if _blank(row.get("source_product_code")) else str(row.get("source_product_code")).strip()
        has_identity = any(not _blank(row.get(f)) for f in _IDENTITY_FIELDS)
        if not has_identity and last_key is not None:
            _merge_continuation(products[last_key], index, row)
            continue
        key = _product_key(model, gtin, title_norm, index, source_product_code=source_code)
        # Один SKU на разных листах (Products + Price List) — один товар, порядок листов не важен.
        if source_code:
            for existing in products.values():
                existing_code = existing.get("source_product_code")
                if existing_code and str(existing_code).casefold() == source_code.casefold():
                    key = existing["key"]
                    break
        variant = _build_variant(index, row, gtin)
        product = products.setdefault(
            key,
            {
                "key": key,
                "model_code": model,
                "source_product_code": source_code,
                "title_raw": variant["title_raw"],
                "title_normalized": title_norm,
                "row_indexes": [],
                "source_pages": [],
                "variants": [],
                "attribute_conflicts": [],
            },
        )
        if product.get("source_product_code") is None and source_code:
            product["source_product_code"] = source_code
        if product["model_code"] is None and model:
            product["model_code"] = model
        if product["title_raw"] is None and variant["title_raw"]:
            product["title_raw"], product["title_normalized"] = variant["title_raw"], title_norm
        product["row_indexes"].append(index)
        _record_source_page(product, row)
        product["variants"].append(variant)
        last_key = key
    return list(products.values())


def _record_source_page(product: dict[str, Any], row: dict[str, Any]) -> None:
    """Запоминает номер страницы PDF, с которой пришла строка (VLM-извлечение)."""
    page = row.get("_source_page_number")
    if page is None:
        return
    try:
        page_no = int(page)
    except TypeError, ValueError:
        return
    pages = product.setdefault("source_pages", [])
    if page_no not in pages:
        pages.append(page_no)


def _merge_continuation(product: dict[str, Any], index: int, row: dict[str, Any]) -> None:
    """Добавляет атрибуты строки-продолжения к последнему варианту, фиксируя расхождения."""
    variant = product["variants"][-1]
    product["row_indexes"].append(index)
    _record_source_page(product, row)
    for name, value in _row_attributes(row).items():
        existing = variant["attributes"].get(name)
        if existing is None:
            variant["attributes"][name] = value
        elif existing != value:
            product["attribute_conflicts"].append(
                {"field": name, "kept": existing, "dropped": value, "row_index": index}
            )


def detect_conflicts(products: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Находит конфликты идентификаторов между товарами и внутри товара; ничего не схлопывает."""
    conflicts: list[dict[str, Any]] = []
    by_gtin: dict[str, set[str]] = defaultdict(set)
    by_code: dict[str, set[str]] = defaultdict(set)
    for product in products:
        titles = {normalize_title(v["title_raw"]) for v in product["variants"] if v["title_raw"]}
        if len(titles) > 1:
            conflicts.append({"type": "TITLE_CONFLICT", "product": product["key"], "values": sorted(titles)})
        seen_codes: dict[str, dict[str, Any]] = {}
        for variant in product["variants"]:
            if variant["gtin"]:
                by_gtin[variant["gtin"]].add(product["key"])
            code = variant["source_product_code"]
            if not code:
                continue
            by_code[code].add(product["key"])
            first = seen_codes.setdefault(code, variant)
            if first is not variant:
                conflicts.extend(_variant_conflicts(product["key"], code, first, variant))
        conflicts.extend(
            {"type": "ATTRIBUTE_CONFLICT", "product": product["key"], **item} for item in product["attribute_conflicts"]
        )
    for gtin, keys in sorted(by_gtin.items()):
        if len(keys) > 1:
            conflicts.append({"type": "GTIN_COLLISION", "value": gtin, "products": sorted(keys)})
    for code, keys in sorted(by_code.items()):
        if len(keys) > 1:
            conflicts.append({"type": "CODE_COLLISION", "value": code, "products": sorted(keys)})
    return conflicts


def _variant_conflicts(
    product_key: str, code: str, first: dict[str, Any], other: dict[str, Any]
) -> list[dict[str, Any]]:
    """Сравнивает две строки с одним кодом позиции по всем коммерческим полям и атрибутам."""
    result: list[dict[str, Any]] = []
    for field in ("gtin", "title_raw", "price_amount", "price_currency", "price_qualifier", "price_basis"):
        if first[field] != other[field]:
            result.append(
                {
                    "type": "VARIANT_FIELD_CONFLICT",
                    "product": product_key,
                    "code": code,
                    "field": field,
                    "values": [first[field], other[field]],
                }
            )
    first_attrs = first.get("attributes") or {}
    other_attrs = other.get("attributes") or {}
    for attr_key in sorted(set(first_attrs) | set(other_attrs)):
        left_val = first_attrs.get(attr_key)
        right_val = other_attrs.get(attr_key)
        if left_val != right_val:
            result.append(
                {
                    "type": "VARIANT_ATTRIBUTE_CONFLICT",
                    "product": product_key,
                    "code": code,
                    "field": attr_key,
                    "values": [left_val, right_val],
                }
            )
    return result
