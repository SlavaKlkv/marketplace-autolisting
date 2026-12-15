"""Роли листов табличных источников (каталог / прайс / варианты / компоненты).

Единый словарь для парсеров CSV/XLSX и сегментации строк до product_structuring:
нельзя превращать служебные листы Variants/Components в отдельные карточки.
"""

from __future__ import annotations

from enum import StrEnum


class SheetRole(StrEnum):
    """Семантическая роль листа в файле поставщика."""

    CATALOG = "catalog"
    PRICE_LIST = "price_list"
    VARIANTS = "variants"
    COMPONENTS = "components"
    METADATA = "metadata"
    UNKNOWN = "unknown"


# Листы, из которых строки не должны становиться отдельными Product/Card.
NON_PRODUCT_SHEET_ROLES: frozenset[SheetRole] = frozenset(
    {
        SheetRole.VARIANTS,
        SheetRole.COMPONENTS,
        SheetRole.METADATA,
    }
)

_PRICE_TOKENS = ("price", "прайс", "цен", "prices", "price_list", "прайс-лист", "price list")
_CATALOG_TOKENS = ("catalog", "каталог", "products", "товар", "sku", "items", "product")
_VARIANT_TOKENS = ("variant", "variants", "вариа", "вариац", "variations", "sku variants")
_COMPONENT_TOKENS = (
    "component",
    "components",
    "компонент",
    "bundle",
    "accessory",
    "accessories",
    "комплектац",
    "bom",
)
_METADATA_TOKENS = ("hidden", "metadata", "meta", "служебн", "internal", "notes_only")


def guess_sheet_role(sheet_name: str) -> SheetRole:
    """Определяет роль листа по имени (детерминированно, без LLM)."""
    lowered = (sheet_name or "").strip().lower()
    if not lowered:
        return SheetRole.UNKNOWN
    if any(token in lowered for token in _METADATA_TOKENS):
        return SheetRole.METADATA
    if any(token in lowered for token in _VARIANT_TOKENS):
        return SheetRole.VARIANTS
    if any(token in lowered for token in _COMPONENT_TOKENS):
        return SheetRole.COMPONENTS
    if any(token in lowered for token in _PRICE_TOKENS):
        return SheetRole.PRICE_LIST
    if any(token in lowered for token in _CATALOG_TOKENS):
        return SheetRole.CATALOG
    return SheetRole.UNKNOWN


def sheet_role_from_hint(raw: str | None) -> SheetRole:
    """Приводит сохранённый hint к SheetRole."""
    if not raw:
        return SheetRole.UNKNOWN
    try:
        return SheetRole(str(raw).strip().lower())
    except ValueError:
        return SheetRole.UNKNOWN
