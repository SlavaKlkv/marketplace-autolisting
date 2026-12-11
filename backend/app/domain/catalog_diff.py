"""Сравнение двух версий каталога: добавленные, удалённые, изменённые товары и варианты."""

from dataclasses import dataclass, field
from typing import Any

_PRODUCT_FIELDS = ("model_code", "title_raw", "title_normalized", "attributes")
_VARIANT_FIELDS = (
    "gtin",
    "title_raw",
    "price_amount",
    "price_currency",
    "price_qualifier",
    "price_basis",
    "attributes",
)


class DuplicateKeyError(ValueError):
    """В одном наборе два товара/варианта с одинаковым ключом — сравнение неоднозначно."""


@dataclass(slots=True)
class CatalogDiff:
    """Результат сравнения по ключу товара."""

    added: list[str] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)
    changed: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    unchanged: list[str] = field(default_factory=list)

    @property
    def has_changes(self) -> bool:
        """Есть ли хоть одно отличие."""
        return bool(self.added or self.removed or self.changed)


def _index(items: list[dict[str, Any]], key_of: Any, label: str) -> dict[str, dict[str, Any]]:
    """Индексирует элементы по ключу, запрещая дубликаты."""
    result: dict[str, dict[str, Any]] = {}
    for item in items:
        key = key_of(item)
        if key in result:
            raise DuplicateKeyError(f"Дублирующийся ключ {label}: {key}")
        result[key] = item
    return result


def _variant_key(variant: dict[str, Any]) -> str:
    """Ключ варианта: код позиции, иначе GTIN, иначе номер строки."""
    return str(variant.get("source_product_code") or variant.get("gtin") or f"row:{variant.get('row_index')}")


def _field_changes(
    old: dict[str, Any], new: dict[str, Any], fields: tuple[str, ...], prefix: str = ""
) -> list[dict[str, Any]]:
    """Список изменений указанных полей."""
    return [
        {"field": f"{prefix}{name}", "old": old.get(name), "new": new.get(name)}
        for name in fields
        if old.get(name) != new.get(name)
    ]


def diff_products(old: list[dict[str, Any]], new: list[dict[str, Any]]) -> CatalogDiff:
    """Сравнивает наборы товаров по `key`, включая вложенные варианты."""
    old_idx = _index(old, lambda p: p["key"], "товара")
    new_idx = _index(new, lambda p: p["key"], "товара")
    diff = CatalogDiff(
        added=sorted(new_idx.keys() - old_idx.keys()),
        removed=sorted(old_idx.keys() - new_idx.keys()),
    )
    for key in sorted(old_idx.keys() & new_idx.keys()):
        changes = _field_changes(old_idx[key], new_idx[key], _PRODUCT_FIELDS)
        changes.extend(_variant_changes(old_idx[key], new_idx[key]))
        if changes:
            diff.changed[key] = changes
        else:
            diff.unchanged.append(key)
    return diff


def _variant_changes(old: dict[str, Any], new: dict[str, Any]) -> list[dict[str, Any]]:
    """Изменения вариантов: добавление, удаление и правки полей."""
    old_v = _index(old.get("variants", []), _variant_key, "варианта")
    new_v = _index(new.get("variants", []), _variant_key, "варианта")
    changes: list[dict[str, Any]] = [
        {"field": f"variant:{key}", "old": None, "new": "added"} for key in sorted(new_v.keys() - old_v.keys())
    ]
    changes.extend(
        {"field": f"variant:{key}", "old": "present", "new": None} for key in sorted(old_v.keys() - new_v.keys())
    )
    for key in sorted(old_v.keys() & new_v.keys()):
        changes.extend(_field_changes(old_v[key], new_v[key], _VARIANT_FIELDS, prefix=f"variant:{key}:"))
    return changes
