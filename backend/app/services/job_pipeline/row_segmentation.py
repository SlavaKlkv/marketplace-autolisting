"""Сегментация извлечённых строк по роли листа до создания Product.

Таблица поставщика часто содержит Products + Variants + Components + HiddenMetadata.
Плоский «все строки → товары → карточки» раздувает каталог. Здесь строки служебных
листов отфильтровываются (и при необходимости позже станут вариантами/связями).
"""

from __future__ import annotations

from dataclasses import dataclass, field
import re
from typing import Any

from app.services.job_pipeline.sheet_roles import (
    NON_PRODUCT_SHEET_ROLES,
    SheetRole,
    sheet_role_from_hint,
)

_SHEET_IN_LOCATOR_RE = re.compile(r":sheet=([^:]+)", re.IGNORECASE)


@dataclass(slots=True)
class SegmentedRows:
    """Строки каталога/прайса vs служебные листы."""

    product_rows: list[dict[str, Any]] = field(default_factory=list)
    variant_rows: list[dict[str, Any]] = field(default_factory=list)
    component_rows: list[dict[str, Any]] = field(default_factory=list)
    skipped_rows: list[dict[str, Any]] = field(default_factory=list)
    skipped_by_role: dict[str, int] = field(default_factory=dict)


def _sheet_name_from_locator(locator: str | None) -> str | None:
    if not locator:
        return None
    match = _SHEET_IN_LOCATOR_RE.search(str(locator))
    return match.group(1) if match else None


def _role_for_row(
    row: dict[str, Any],
    locator: dict[str, str] | None,
    *,
    sheet_roles: dict[str, SheetRole],
) -> SheetRole:
    """Роль строки: явный `_sheet_role`, затем лист из локатора, иначе UNKNOWN."""
    from app.services.job_pipeline.sheet_roles import guess_sheet_role

    explicit = row.get("_sheet_role") or row.get("sheet_role_hint")
    if explicit:
        return sheet_role_from_hint(str(explicit))
    if locator:
        for value in locator.values():
            sheet = _sheet_name_from_locator(value)
            if not sheet:
                continue
            if sheet in sheet_roles:
                return sheet_roles[sheet]
            return guess_sheet_role(sheet)
    return SheetRole.UNKNOWN


def build_sheet_role_index(blocks: list[dict[str, Any]]) -> dict[str, SheetRole]:
    """Индекс имя листа → роль из sheet_summary / ячеек."""
    from app.services.job_pipeline.sheet_roles import guess_sheet_role

    roles: dict[str, SheetRole] = {}
    for block in blocks:
        meta = block.get("metadata") or {}
        sheet = meta.get("sheet")
        if not sheet:
            continue
        hint = meta.get("sheet_role_hint")
        if hint:
            roles[str(sheet)] = sheet_role_from_hint(str(hint))
        elif str(sheet) not in roles:
            roles[str(sheet)] = guess_sheet_role(str(sheet))
    return roles


def segment_table_rows(
    rows: list[dict[str, Any]],
    locators: list[dict[str, str]] | None = None,
    *,
    blocks: list[dict[str, Any]] | None = None,
) -> SegmentedRows:
    """Оставляет в product_rows только каталог/прайс/unknown; Variants/Components отсекает."""
    sheet_roles = build_sheet_role_index(blocks or [])
    result = SegmentedRows()
    locator_list = list(locators or [])
    for index, row in enumerate(rows):
        locator = locator_list[index] if index < len(locator_list) else None
        role = _role_for_row(row, locator, sheet_roles=sheet_roles)
        tagged = {**row, "_sheet_role": role.value}
        if role in NON_PRODUCT_SHEET_ROLES:
            result.skipped_by_role[role.value] = result.skipped_by_role.get(role.value, 0) + 1
            if role == SheetRole.VARIANTS:
                result.variant_rows.append(tagged)
            elif role == SheetRole.COMPONENTS:
                result.component_rows.append(tagged)
            else:
                result.skipped_rows.append(tagged)
            continue
        result.product_rows.append(tagged)
    return result
