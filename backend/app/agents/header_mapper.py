"""LLM-маппинг неизвестных заголовков таблиц (CSV/XLSX) по шапке и нескольким строкам примера."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from app.agents.catalog_extraction import _as_dict, _cell_position, _looks_like_key_value_headers
from app.logging_config import get_logger
from app.providers.contracts import ModelProvider

logger = get_logger(__name__)

CANONICAL_TABLE_FIELDS: frozenset[str] = frozenset(
    {
        "title",
        "model_code",
        "source_product_code",
        "gtin",
        "price",
        "currency",
        "brand",
        "description",
        "category",
    }
)

_HEADER_MAPPING_PROMPT = (
    "Сопоставь неизвестные заголовки колонок таблицы прайс-листа поставщика с каноническими полями товара.\n"
    "Допустимые поля: title (название/описание товара), model_code (код/название модели), "
    "source_product_code (артикул/SKU поставщика), gtin (штрихкод/EAN/UPC), price (цена), "
    "currency (валюта), brand (бренд/производитель), description (подробное описание/примечание), "
    "category (категория).\n"
    "Если колонка является технической характеристикой (например цвет, размер, вес, единица измерения, "
    "упаковка) и не относится к перечисленным полям — верни для неё null.\n"
    'Верни один JSON-объект вида {"mapping": {"<оригинальный заголовок>": "<поле или null>"}}.'
)


def _collect_grid(
    blocks: list[Any],
) -> tuple[dict[str, dict[int, dict[int, dict[str, Any]]]], dict[str, int]]:
    """Раскладывает ячейки по таблицам/строкам/колонкам и запоминает явные шапки."""
    cells: dict[str, dict[int, dict[int, dict[str, Any]]]] = {}
    header_rows: dict[str, int] = {}
    for raw in blocks:
        block = _as_dict(raw)
        btype = block.get("block_type")
        if btype in {"sheet_error", "empty_row"}:
            continue
        position = _cell_position(block)
        if position is None:
            continue
        table, row, col = position
        meta = block.get("metadata") or {}
        if btype == "header_cell" or meta.get("is_header_row") == "true":
            header_rows[table] = row
        cells.setdefault(table, {}).setdefault(row, {})[col] = block
    return cells, header_rows


def _table_headers(grid: dict[int, dict[int, dict[str, Any]]], header_row: int) -> dict[int, str]:
    """Заголовки колонок одной таблицы: колонка → непустой текст шапки."""
    table_headers: dict[int, str] = {}
    for col in sorted(grid[header_row]):
        header = str(grid[header_row][col].get("raw_content", "")).strip()
        if header:
            table_headers[col] = header
    return table_headers


def _sample_rows(
    grid: dict[int, dict[int, dict[str, Any]]],
    header_row: int,
    table_headers: dict[int, str],
    *,
    max_sample_rows: int,
) -> list[dict[str, str]]:
    """Первые непустые строки данных таблицы (не больше `max_sample_rows`)."""
    rows: list[dict[str, str]] = []
    for row_no in sorted(r for r in grid if r > header_row):
        if len(rows) >= max_sample_rows:
            break
        row_dict: dict[str, str] = {}
        for col in sorted(grid[row_no]):
            col_header = table_headers.get(col)
            if not col_header:
                continue
            value = str(grid[row_no][col].get("raw_content", "")).strip()
            if value:
                row_dict[col_header] = value
        if row_dict:
            rows.append(row_dict)
    return rows


def extract_table_preview(
    blocks: list[Any],
    *,
    max_sample_rows: int = 3,
) -> tuple[list[str], list[dict[str, str]]]:
    """Собирает уникальные заголовки колонок и до `max_sample_rows` первых строк данных из блоков таблицы."""
    cells, header_rows = _collect_grid(blocks)
    headers: list[str] = []
    seen_headers: set[str] = set()
    sample_rows: list[dict[str, str]] = []

    for table in sorted(cells):
        grid = cells[table]
        header_row = header_rows.get(table, min(grid))
        table_headers = _table_headers(grid, header_row)
        for header in table_headers.values():
            lowered = header.lower()
            if lowered not in seen_headers:
                seen_headers.add(lowered)
                headers.append(header)
        sample_rows.extend(
            _sample_rows(grid, header_row, table_headers, max_sample_rows=max_sample_rows - len(sample_rows))
        )
        if len(sample_rows) >= max_sample_rows:
            break

    return headers, sample_rows[:max_sample_rows]


def _blocks_for_product_sheets(blocks: list[Any]) -> list[Any]:
    """Оставляет ячейки каталога/прайса; Variants/Components не гоняем в LLM-маппинг шапки."""
    # Импорт внутри: `sheet_roles` живёт в пакете job_pipeline, чей `__init__`
    # тянет runner → header_mapper — иначе получается цикл при импорте модуля первым.
    from app.services.job_pipeline.sheet_roles import NON_PRODUCT_SHEET_ROLES, sheet_role_from_hint

    filtered: list[Any] = []
    saw_sheet = False
    for raw in blocks:
        block = _as_dict(raw)
        meta = block.get("metadata") or {}
        if meta.get("sheet"):
            saw_sheet = True
        hint = meta.get("sheet_role_hint")
        if hint and sheet_role_from_hint(str(hint)) in NON_PRODUCT_SHEET_ROLES:
            continue
        filtered.append(raw)
    # DOCX/PDF без sheet metadata — не фильтруем
    return filtered if saw_sheet else blocks


def infer_header_mapping(
    blocks: list[Any],
    *,
    provider: ModelProvider | None,
    known_lookup: Mapping[str, str],
    max_sample_rows: int = 3,
) -> dict[str, str]:
    """Определяет маппинг неизвестных заголовков таблицы через LLM; возвращает dict[lower_header, canonical_field]."""
    if provider is None:
        return {}

    mapping_blocks = _blocks_for_product_sheets(blocks)
    headers, sample_rows = extract_table_preview(mapping_blocks, max_sample_rows=max_sample_rows)
    if not headers:
        return {}
    if _looks_like_key_value_headers(headers):
        logger.info("table_header_mapping_skipped_key_value_sheet", headers=headers)
        return {}

    unmapped = [header for header in headers if header.strip().lower() not in known_lookup]
    if not unmapped:
        return {}

    try:
        raw = provider.generate_structured(
            prompt=_HEADER_MAPPING_PROMPT,
            schema_name="TableHeaderMapping",
            payload={
                "unmapped_headers": unmapped,
                "all_headers": headers,
                "sample_rows": sample_rows,
            },
        )
    except Exception as exc:
        logger.warning(
            "table_header_mapping_failed",
            error=type(exc).__name__,
            detail=str(exc),
            unmapped_count=len(unmapped),
        )
        return {}

    raw_mapping = raw.get("mapping")
    if not isinstance(raw_mapping, Mapping):
        return {}

    allowed_keys = {header.strip().lower() for header in unmapped}
    validated: dict[str, str] = {}
    for key, value in raw_mapping.items():
        if not isinstance(key, str) or not isinstance(value, str):
            continue
        normalized_key = key.strip().lower()
        normalized_val = value.strip()
        if normalized_key in allowed_keys and normalized_val in CANONICAL_TABLE_FIELDS:
            validated[normalized_key] = normalized_val
    return validated
