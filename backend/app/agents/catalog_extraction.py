"""Catalog Extraction Agent: детерминированное извлечение evidence из блоков парсеров (без LLM)."""

from collections.abc import Mapping
import dataclasses
from decimal import Decimal
import re
from typing import Any
from uuid import UUID

from app.agents.contracts import CatalogExtractionResult
from app.domain.normalization import (
    normalize_currency,
    normalize_gtin,
    normalize_model_code,
    parse_decimal_amount,
)
from app.schemas.domain import FieldEvidenceContract
from app.schemas.enums import AssociationStatus, EvidenceSourceType, ExtractionRoute

# Синонимы заголовков (RU/EN) → каноническое поле; сравнение по нижнему регистру
DEFAULT_HEADER_SYNONYMS: dict[str, tuple[str, ...]] = {
    "title": ("название", "наименование", "товар", "title", "name", "product name"),
    "model_code": ("модель", "код модели", "model", "model code", "артикул производителя"),
    "source_product_code": ("артикул", "код", "код товара", "sku", "supplier sku", "vendor sku", "product code"),
    "gtin": ("gtin", "ean", "штрихкод", "штрих-код", "barcode"),
    "price": ("цена", "стоимость", "price"),
    "currency": ("валюта", "currency"),
    "brand": ("бренд", "марка", "brand"),
}
_COORDINATE_RE = re.compile(r"^([A-Za-z]+)(\d+)$")
_TEXT_LINE_RE = re.compile(r"^\s*([^:：\n]{1,60})\s*[:：]\s*(.+?)\s*$", re.MULTILINE)
_SKIPPED_TYPES = frozenset({"empty_row", "sheet_summary", "header_cell"})


@dataclasses.dataclass(slots=True)
class TableExtraction:
    """Строки таблицы в виде словарей полей и локаторы ячеек для каждой строки."""

    rows: list[dict[str, Any]] = dataclasses.field(default_factory=list)
    locators: list[dict[str, str]] = dataclasses.field(default_factory=list)


def _as_dict(block: Any) -> dict[str, Any]:
    """Приводит `ParsedBlock` или dict к словарю."""
    if isinstance(block, Mapping):
        return dict(block)
    return dataclasses.asdict(block)


def _column_index(letters: str) -> int:
    """Номер колонки Excel по буквам (A→1)."""
    value = 0
    for char in letters.upper():
        value = value * 26 + (ord(char) - 64)
    return value


def _cell_position(block: dict[str, Any]) -> tuple[str, int, int] | None:
    """Определяет (таблица, строка, колонка) по метаданным csv/xlsx либо None."""
    meta = block.get("metadata") or {}
    locator = str(block.get("source_locator", ""))
    if meta.get("row") is not None and meta.get("col") is not None:
        return locator.split(":row=")[0], int(meta["row"]), int(meta["col"])
    match = _COORDINATE_RE.match(str(meta.get("coordinate", "")))
    if match:
        return locator.split(":cell=")[0], int(match.group(2)), _column_index(match.group(1))
    return None


def _cell_value(block: dict[str, Any], issues: list[dict[str, Any]]) -> str | None:
    """Значение ячейки с учётом формул: берётся кэш, без него — проблема и пропуск."""
    meta = block.get("metadata") or {}
    value = str(block.get("raw_content", ""))
    if meta.get("formula"):
        cached = meta.get("cached_value")
        if cached is None:
            issues.append({"type": "FORMULA_WITHOUT_CACHED_VALUE", "locator": block.get("source_locator")})
            return None
        value = str(cached)
    return value.strip() or None


class CatalogExtractionAgent:
    """Извлекает кандидатов evidence из таблиц и «Поле: значение» текста по словарю заголовков."""

    def __init__(self, header_synonyms: dict[str, tuple[str, ...]] | None = None) -> None:
        synonyms = header_synonyms or DEFAULT_HEADER_SYNONYMS
        self._lookup = {alias.lower(): field for field, aliases in synonyms.items() for alias in aliases}

    @property
    def known_headers(self) -> Mapping[str, str]:
        """Возвращает словарь известных заголовков в нижнем регистре → каноническое поле."""
        return self._lookup

    def map_header(self, header: str, header_mapping: dict[str, str] | None = None) -> str | None:
        """Каноническое поле для заголовка: сначала подтверждённый mapping, затем синонимы."""
        key = header.strip().lower()
        if header_mapping and key in header_mapping:
            return header_mapping[key]
        return self._lookup.get(key)

    def extract_rows(
        self, blocks: list[Any], header_mapping: dict[str, str] | None = None
    ) -> tuple[TableExtraction, list[dict[str, Any]]]:
        """Собирает строки таблиц из ячеек; неизвестные заголовки остаются атрибутами под своим именем."""
        issues: list[dict[str, Any]] = []
        cells: dict[str, dict[int, dict[int, dict[str, Any]]]] = {}
        header_rows: dict[str, int] = {}
        for raw in blocks:
            block = _as_dict(raw)
            btype = block.get("block_type")
            if btype == "sheet_error":
                issues.append(
                    {"type": "SHEET_ERROR", "locator": block.get("source_locator"), "metadata": block.get("metadata")}
                )
                continue
            position = _cell_position(block)
            if position is None or btype == "empty_row":
                continue
            table, row, col = position
            meta = block.get("metadata") or {}
            if btype == "header_cell" or meta.get("is_header_row") == "true":
                header_rows[table] = row
            cells.setdefault(table, {}).setdefault(row, {})[col] = block
        result = TableExtraction()
        for table in sorted(cells):
            grid = cells[table]
            header_row = header_rows.get(table, min(grid))
            headers = {col: str(block.get("raw_content", "")).strip() for col, block in grid[header_row].items()}
            for row_no in sorted(r for r in grid if r != header_row and r > header_row):
                self._add_row(result, grid[row_no], headers, header_mapping, issues)
        return result, issues

    def _add_row(
        self,
        result: TableExtraction,
        row_cells: dict[int, dict[str, Any]],
        headers: dict[int, str],
        header_mapping: dict[str, str] | None,
        issues: list[dict[str, Any]],
    ) -> None:
        """Добавляет одну строку: поля, локаторы и флаги скрытых строк."""
        row: dict[str, Any] = {}
        locators: dict[str, str] = {}
        hidden_reported = False
        for col in sorted(row_cells):
            block = row_cells[col]
            header = headers.get(col)
            if not header:
                continue
            meta = block.get("metadata") or {}
            if meta.get("hidden_row") == "true" and not hidden_reported:
                issues.append({"type": "HIDDEN_ROW", "locator": block.get("source_locator")})
                hidden_reported = True
            value = _cell_value(block, issues)
            if value is None:
                continue
            field = self.map_header(header, header_mapping) or header
            row[field] = value
            locators[field] = str(block.get("source_locator"))
        if not row or self._is_repeated_header(row, header_mapping):
            return
        result.rows.append(row)
        result.locators.append(locators)

    def _is_repeated_header(self, row: dict[str, Any], header_mapping: dict[str, str] | None) -> bool:
        """Повтор шапки: каждое значение само является заголовком своей колонки."""
        return all(self.map_header(str(value), header_mapping) == field for field, value in row.items())

    def run(
        self,
        processing_job_id: UUID,
        blocks: list[Any],
        header_mapping: dict[str, str] | None = None,
    ) -> CatalogExtractionResult:
        """Формирует evidence (SOURCE_DOCUMENT, UNLINKED, DETERMINISTIC) и список проблем."""
        extraction, issues = self.extract_rows(blocks, header_mapping)
        result = CatalogExtractionResult(processing_job_id=processing_job_id, issues=issues)
        known_fields = set(DEFAULT_HEADER_SYNONYMS) | set((header_mapping or {}).values())
        for row, locators in zip(extraction.rows, extraction.locators, strict=True):
            for field, value in row.items():
                if field in known_fields:
                    self._add_evidence(result, field, value, locators[field])
        for raw in blocks:
            block = _as_dict(raw)
            family = block.get("block_family")
            btype = block.get("block_type")
            if family == "text" or btype in {"pdf_page", "paragraph", "document"}:
                self._extract_text(result, block, header_mapping)
        return result

    def _extract_text(
        self, result: CatalogExtractionResult, block: dict[str, Any], header_mapping: dict[str, str] | None
    ) -> None:
        """Извлекает «Поле: значение» из текстового/страничного блока по известным заголовкам."""
        for match in _TEXT_LINE_RE.finditer(str(block.get("raw_content", ""))):
            field = self.map_header(match.group(1), header_mapping)
            if field:
                self._add_evidence(result, field, match.group(2), str(block.get("source_locator")))

    def _add_evidence(self, result: CatalogExtractionResult, field: str, raw: str, locator: str) -> None:
        """Создаёт evidence с нормализацией по типу поля; невалидные значения идут в issues."""
        normalized = self._normalize(field, raw)
        if normalized is None:
            result.issues.append({"type": "INVALID_VALUE", "field": field, "raw": raw, "locator": locator})
            return
        evidence = FieldEvidenceContract(
            processing_job_id=result.processing_job_id,
            target_field=field,
            association_status=AssociationStatus.UNLINKED,
            source_type=EvidenceSourceType.SOURCE_DOCUMENT,
            raw_value=raw,
            normalized_candidate=normalized,
            extraction_route=ExtractionRoute.DETERMINISTIC,
        )
        result.evidence.append(evidence)
        result.evidence_locators[str(evidence.id)] = locator

    @staticmethod
    def _normalize(field: str, raw: str) -> str | None:
        """Нормализует значение поля; None означает невалидное значение."""
        if field == "gtin":
            return normalize_gtin(raw)
        if field == "model_code":
            return normalize_model_code(raw)
        if field == "currency":
            return normalize_currency(raw)
        if field == "price":
            amount: Decimal | None = parse_decimal_amount(raw)
            return None if amount is None else format(amount, "f")
        return " ".join(raw.split()) or None
