"""Catalog Extraction Agent: детерминированное извлечение evidence из блоков парсеров (без LLM)."""

from collections.abc import Mapping
import dataclasses
from decimal import Decimal
import re
from typing import Any
from uuid import UUID

from app.agents.card_content.generators import truncate
from app.agents.contracts import CatalogExtractionResult
from app.domain.normalization import (
    format_money_amount,
    normalize_currency,
    normalize_gtin,
    normalize_model_code,
    parse_decimal_amount,
)
from app.schemas.domain import FieldEvidenceContract
from app.schemas.enums import AssociationStatus, EvidenceSourceType, ExtractionRoute

# Синонимы заголовков (RU/EN) → каноническое поле; сравнение по нижнему регистру
DEFAULT_HEADER_SYNONYMS: dict[str, tuple[str, ...]] = {
    "title": (
        "название",
        "наименование",
        "товар",
        "название товара",
        "наименование товара",
        "title",
        "name",
        "product name",
        "product",
    ),
    "model_code": (
        "модель",
        "код модели",
        "model",
        "model code",
        "manufacturer model code",
        "артикул производителя",
    ),
    "source_product_code": (
        "артикул",
        "код",
        "код товара",
        "sku",
        "supplier sku",
        "vendor sku",
        "product code",
        "variant_sku",
        "variant sku",
    ),
    "parent_sku": ("parent_sku", "parent sku", "parent", "родитель", "parent product", "bundle_sku", "bundle sku"),
    "gtin": ("gtin", "ean", "штрихкод", "штрих-код", "barcode"),
    "price": ("цена", "стоимость", "price", "price usd", "price_usd", "price eur", "amount"),
    "currency": ("валюта", "currency"),
    "brand": ("бренд", "марка", "brand"),
    "unit": ("ед", "ед. изм.", "единица", "unit", "uom"),
    "color": ("цвет", "color", "colour"),
    "dimensions": ("размер", "размеры", "dimensions", "size", "габариты", "case size"),
    "material": ("материал", "material"),
    "relation_type": ("relation", "relation_type", "связь", "тип связи"),
    "quantity": ("quantity", "qty", "кол-во", "количество"),
    "description": ("description", "note", "notes", "описание", "примечание", "комментарий"),
}
_COORDINATE_RE = re.compile(r"^([A-Za-z]+)(\d+)$")
_LOCATOR_ROW_COL_RE = re.compile(r"^(?P<table>.+):row=(?P<row>\d+):col=(?P<col>\d+)$")
_TEXT_LINE_RE = re.compile(r"^\s*([^:：\n]{1,60})\s*[:：]\s*(.+?)\s*$", re.MULTILINE)
_PARAGRAPH_LOCATOR_RE = re.compile(r"^(?P<group>.+?):paragraph=\d+$")
_SLIDE_LOCATOR_RE = re.compile(r"^(?P<group>.+?:slide=\d+):")
_MONEY_TOKEN_RE = re.compile(r"USD|EUR|RUB|CNY|GBP|JPY|₽|€|\$|руб\.?", re.IGNORECASE)
_IDENTITY_FIELDS = ("title", "model_code", "source_product_code", "gtin")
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


def _labeled_group_prefix(locator: str) -> str | None:
    """Группа склейки подписанных абзацев: файл DOCX или конкретный слайд PPTX."""
    match = _PARAGRAPH_LOCATOR_RE.match(locator)
    if match:
        return f"paragraph:{match.group('group')}"
    match = _SLIDE_LOCATOR_RE.match(locator)
    if match:
        return f"slide:{match.group('group')}"
    return None


def _merge_labeled(current: dict[str, Any], labeled: dict[str, str]) -> None:
    """Дописывает поля абзаца к открытому товару и пересчитывает цену/валюту."""
    for field, value in labeled.items():
        current[field] = value
    _attach_currency(current)


def _looks_like_key_value_headers(headers: list[str]) -> bool:
    """Шапка «поле / значение» для pivot-листов.

    Нужны оба маркера: иначе строка данных вроде «Название | Oppo K1» ошибочно
    принимается за шапку (синоним title), а настоящая «Поле | Значение» теряется.
    """
    if len(headers) != 2:
        return False
    left, right = (header.strip().lower() for header in headers)
    field_tokens = ("field", "поле", "attribute", "property", "ключ", "key", "label")
    value_tokens = ("value", "значение", "source value", "val", "data")
    left_is_field = any(token in left for token in field_tokens)
    right_is_value = any(token in right for token in value_tokens)
    return left_is_field and right_is_value


def _column_index(letters: str) -> int:
    """Номер колонки Excel по буквам (A→1)."""
    value = 0
    for char in letters.upper():
        value = value * 26 + (ord(char) - 64)
    return value


def _cell_position(block: dict[str, Any]) -> tuple[str, int, int] | None:
    """Определяет (таблица, строка, колонка) по метаданным или адресу ячейки в локаторе."""
    meta = block.get("metadata") or {}
    locator = str(block.get("source_locator", ""))
    if meta.get("row") is not None and meta.get("col") is not None:
        return locator.split(":row=")[0], int(meta["row"]), int(meta["col"])
    match = _COORDINATE_RE.match(str(meta.get("coordinate", "")))
    if match:
        return locator.split(":cell=")[0], int(match.group(2)), _column_index(match.group(1))
    locator_match = _LOCATOR_ROW_COL_RE.match(locator)
    if locator_match:
        return locator_match.group("table"), int(locator_match.group("row")), int(locator_match.group("col"))
    return None


def _attach_currency(row: dict[str, Any]) -> None:
    """Выделяет код валюты из текста цены, если отдельного поля валюты нет."""
    price = row.get("price")
    if not isinstance(price, str) or row.get("currency"):
        return
    token = _MONEY_TOKEN_RE.search(price)
    amount = parse_decimal_amount(price)
    if token is None or amount is None:
        return
    row["currency"] = normalize_currency(token.group(0)) or token.group(0)
    row["price"] = format_money_amount(amount, row["currency"])


def _sync_derived_currency_locator(row: dict[str, Any], locators: dict[str, str]) -> None:
    """Если currency выведен из price — локатор тот же, иначе evidence падает с KeyError."""
    if "currency" in row and "currency" not in locators and "price" in locators:
        locators["currency"] = locators["price"]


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


# Предел длины заголовка — как `ContentLimits.title_max_length` в профиле контента (120).
# Извлечение не зависит от профиля, поэтому держим согласованную константу.
MAX_DERIVED_TITLE_LENGTH = 120


def _title_from_note(first_line: str) -> str:
    """Заголовок из заметки: часть до разделителя (`—`/`–`/`;`) либо обрезка по словам."""
    title_part = re.split(r"\s+[—–]\s+|;\s*", first_line, maxsplit=1)[0].strip()
    if len(title_part) <= MAX_DERIVED_TITLE_LENGTH:
        return title_part
    return truncate(title_part, MAX_DERIVED_TITLE_LENGTH).strip()


# Колонки-идентификаторы строки регламентных таблиц (манифестов), когда канонических полей нет.
_FALLBACK_ID_HEADER_RE = re.compile(
    r"^(?:id|sample[_\s-]?id|row[_\s-]?id|item[_\s-]?id|record[_\s-]?id|code|no|№|номер)$",
    re.IGNORECASE,
)
_FALLBACK_TITLE_HEADER_RE = re.compile(
    r"^(?:scenario|observed[_\s-]?scenario|description|desc|summary|subject|caption|about|name)$",
    re.IGNORECASE,
)


def _fallback_identity_for_headers(headers: dict[int, str]) -> dict[int, str]:
    """Канонические поля-идентификаторы для таблиц без SKU/title/model (регламентные манифесты).

    Обычный каталог без узнаваемых заголовков (например, выгрузка с колонками
    `Sample ID`, `Catalog ID`, `Observed scenario`) иначе схлопывается
    в один безымянный товар: у строк нет ни SKU, ни title, ни price/model.
    Групповая колонка (`Catalog ID`) остаётся обычным атрибутом, чтобы разные
    строки одной группы не склеивались в один товар-вариант.
    """
    if any(
        header.strip().lower() in ("title", "source_product_code", "model_code", "gtin") for header in headers.values()
    ):
        return {}
    by_norm = {header.strip().lower(): col for col, header in headers.items() if header.strip()}
    mapping: dict[int, str] = {}
    for norm, col in by_norm.items():
        if _FALLBACK_ID_HEADER_RE.match(norm):
            mapping.setdefault(col, "source_product_code")
        elif _FALLBACK_TITLE_HEADER_RE.match(norm):
            mapping.setdefault(col, "title")
    # Без идентификатора и без заголовка fallback не включаем: это не каталог.
    if not any(field in mapping.values() for field in ("source_product_code", "title")):
        return {}
    return mapping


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
        """Каноническое поле для заголовка: сначала подтверждённый mapping, затем синонимы.

        `supplier_sku` / `price_usd` нормализуются так же, как `supplier sku` / `price usd`,
        чтобы детерминированный путь не зависел от LLM-маппинга шапки.
        """
        key = header.strip().lower()
        key_spaced = key.replace("_", " ").replace("-", " ")
        if header_mapping:
            if key in header_mapping:
                return header_mapping[key]
            if key_spaced in header_mapping:
                return header_mapping[key_spaced]
        return self._lookup.get(key) or self._lookup.get(key_spaced)

    def fallback_header_fields(
        self,
        headers: dict[int, str],
        header_mapping: dict[str, str] | None = None,
    ) -> dict[int, str]:
        """Fallback-маппинг колонок таблицы без канонических заголовков.

        Возвращает dict[col -> canonical_field] для служебных/манифестных таблиц
        (колонки вроде `Sample ID`, `Catalog ID`, `Observed scenario`), где иначе
        строки не имеют ни SKU, ни `title`, ни `model_code`, ни `price` и склеиваются
        в один пустой товар. При наличии любого канонического заголовка (или его
        подтверждённого LLM-маппинга) fallback не применяется.
        """
        effective_headers = dict(headers)
        if header_mapping:
            for col, header in list(effective_headers.items()):
                mapped = header_mapping.get(header.strip().lower()) or header_mapping.get(
                    header.strip().lower().replace("_", " ").replace("-", " ")
                )
                if mapped:
                    effective_headers[col] = mapped
        # Синонимы-заголовки (SKU/Артикул/title) тоже блокируют fallback.
        if any(self.map_header(header, header_mapping) for header in effective_headers.values()):
            return {}
        return _fallback_identity_for_headers(effective_headers)

    def extract_rows(
        self, blocks: list[Any], header_mapping: dict[str, str] | None = None
    ) -> tuple[TableExtraction, list[dict[str, Any]]]:
        """Собирает строки таблиц из ячеек; неизвестные заголовки остаются атрибутами под своим именем.

        Для таблиц без канонических заголовков (манифесты с `Sample ID`,
        `Observed scenario`) включается fallback-идентичность, иначе все строки
        выглядят одинаково пустыми и склеиваются в один товар.
        """
        issues: list[dict[str, Any]] = []
        cells: dict[str, dict[int, dict[int, dict[str, Any]]]] = {}
        header_rows: dict[str, int] = {}
        explicit_headers: dict[str, bool] = {}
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
                explicit_headers[table] = True
            cells.setdefault(table, {}).setdefault(row, {})[col] = block
        result = TableExtraction()
        for table in sorted(cells):
            grid = cells[table]
            has_explicit_header = bool(explicit_headers.get(table))
            header_row = header_rows[table] if table in header_rows else self._detect_header_row(grid, header_mapping)
            headers = {col: str(block.get("raw_content", "")).strip() for col, block in grid[header_row].items()}
            fallback: dict[int, str] = {}
            headerless = (
                not has_explicit_header
                and header_row == min(grid)
                and not self._row_has_known_header(headers, header_mapping)
            )
            # XLSX-ячейки без `is_header_row` (cell/coordinate) — не CSV-без-шапки: у них
            # шапка может быть просто не помечена; позиционные имена ломают существующий разбор.
            has_row_metadata = bool(grid[min(grid)]) and all(
                "row" in (block.get("metadata") or {}) for block in grid[min(grid)].values()
            )
            # Таблица-обрывок без шапки (одна ячейка `x` в row=1) — не CSV-каталог:
            # позиционные имена даём только многоколоночным таблицам с данными ниже.
            has_data_rows = any(row_no > header_row for row_no in grid)
            use_positional = headerless and has_row_metadata and len(headers) >= 2 and has_data_rows
            if use_positional:
                # CSV без строки заголовков: колонки получают позиционные имена, а строка 0 —
                # обычная строка товара (иначе Data-значения `A-1/Chair/100` станут ключами полей).
                headers = {col: f"column_{col + 1}" for col in headers}
                first_col = min(headers) if headers else None
                if first_col is not None and grid[min(grid)].get(first_col):
                    fallback = {first_col: "source_product_code"}
                    title_col = first_col + 1
                    if title_col in headers:
                        fallback[title_col] = "title"
            if self._pivot_key_value_sheet(result, grid, header_row, headers, header_mapping, issues):
                continue
            if self._recover_misdetected_key_value_sheet(result, grid, header_mapping, issues):
                continue
            fallback = fallback or self.fallback_header_fields(headers, header_mapping)
            first_data_row = header_row if use_positional else header_row + 1
            for row_no in sorted(r for r in grid if r >= first_data_row):
                self._add_row(result, grid[row_no], headers, header_mapping, issues, fallback_fields=fallback)
        return result, issues

    def _row_has_known_header(self, headers: dict[int, str], header_mapping: dict[str, str] | None) -> bool:
        """Похожа ли строка на шапку: хотя бы один заголовок распознан по синонимам/маппингу."""
        return any(self.map_header(header, header_mapping) for header in headers.values() if header)

    def _row_header_texts(self, grid: dict[int, dict[int, dict[str, Any]]], row_no: int) -> list[str]:
        """Непустые тексты ячеек строки слева направо."""
        texts: list[str] = []
        for col in sorted(grid.get(row_no, {})):
            text = str(grid[row_no][col].get("raw_content") or "").strip()
            if text:
                texts.append(text)
        return texts

    def _detect_header_row(
        self,
        grid: dict[int, dict[int, dict[str, Any]]],
        header_mapping: dict[str, str] | None,
    ) -> int:
        """Ищет строку шапки по синонимам; пропускает баннер вроде «Supplier catalog | Version».

        Явная шапка «Поле | Значение» важнее строки данных «Название | Oppo K1»,
        иначе XLSX без `is_header_row` сворачивает атрибуты в отдельные товары.
        """
        for row_no in sorted(grid)[:12]:
            texts = self._row_header_texts(grid, row_no)
            if _looks_like_key_value_headers(texts):
                return row_no
        best_row = min(grid)
        best_score = -1
        for row_no in sorted(grid)[:12]:
            mapped = 0
            for block in grid[row_no].values():
                text = str(block.get("raw_content") or "").strip()
                if text and self.map_header(text, header_mapping):
                    mapped += 1
            if mapped > best_score:
                best_score = mapped
                best_row = row_no
            if mapped >= 3:
                break
        return best_row

    def _collect_key_value_pairs(
        self,
        grid: dict[int, dict[int, dict[str, Any]]],
        *,
        left: int,
        right: int,
        row_numbers: list[int],
        header_mapping: dict[str, str] | None,
        issues: list[dict[str, Any]],
    ) -> tuple[list[tuple[str, str, str]], int]:
        """Собирает пары (label, value, locator) и число известных labels."""
        pairs: list[tuple[str, str, str]] = []
        known_labels = 0
        for row_no in row_numbers:
            left_block = grid[row_no].get(left)
            right_block = grid[row_no].get(right)
            if left_block is None or right_block is None:
                continue
            label = _cell_value(left_block, issues)
            value = _cell_value(right_block, issues)
            if not label or not value:
                continue
            if _looks_like_key_value_headers([label, value]):
                continue
            if self.map_header(label, header_mapping):
                known_labels += 1
            pairs.append((label, value, str(right_block.get("source_locator"))))
        return pairs, known_labels

    def _append_pivoted_product(
        self,
        result: TableExtraction,
        pairs: list[tuple[str, str, str]],
        header_mapping: dict[str, str] | None,
    ) -> None:
        """Добавляет одну карточку из списка пар поле→значение."""
        row: dict[str, Any] = {}
        locators: dict[str, str] = {}
        for label, value, locator in pairs:
            field = self.map_header(label, header_mapping) or label
            row[field] = value
            locators[field] = locator
        _attach_currency(row)
        _sync_derived_currency_locator(row, locators)
        if row:
            result.rows.append(row)
            result.locators.append(locators)

    def _pivot_key_value_sheet(
        self,
        result: TableExtraction,
        grid: dict[int, dict[int, dict[str, Any]]],
        header_row: int,
        headers: dict[int, str],
        header_mapping: dict[str, str] | None,
        issues: list[dict[str, Any]],
    ) -> bool:
        """Собирает одну карточку из листа «поле слева, значение справа».

        Обычная таблица товаров (колонки уже похожи на артикул, название, цену) не сворачивается.
        """
        columns = [col for col in sorted(headers) if headers[col]]
        if len(columns) != 2:
            return False
        left, right = columns
        header_texts = [headers[left], headers[right]]
        # Шапка «Поле|Значение» — pivot; «Название|SKU» как колонки каталога — нет.
        if not _looks_like_key_value_headers(header_texts):
            if self.map_header(headers[left], header_mapping) or self.map_header(headers[right], header_mapping):
                return False
        # Баннер «Supplier catalog | Version» даёт ровно 2 колонки в первой строке,
        # но ниже обычная широкая таблица — такой лист нельзя сворачивать в pivot.
        data_rows = [row for row in grid if row != header_row and row > header_row]
        wide_rows = 0
        for row_no in data_rows:
            filled = 0
            for block in grid[row_no].values():
                if str(block.get("raw_content") or "").strip():
                    filled += 1
                    if filled > 2:
                        wide_rows += 1
                        break
        if wide_rows >= 2:
            return False
        pairs, known_labels = self._collect_key_value_pairs(
            grid,
            left=left,
            right=right,
            row_numbers=sorted(data_rows),
            header_mapping=header_mapping,
            issues=issues,
        )
        if known_labels < 2:
            return False
        self._append_pivoted_product(result, pairs, header_mapping)
        return True

    def _recover_misdetected_key_value_sheet(
        self,
        result: TableExtraction,
        grid: dict[int, dict[int, dict[str, Any]]],
        header_mapping: dict[str, str] | None,
        issues: list[dict[str, Any]],
    ) -> bool:
        """Pivot, если шапкой ошибочно взяли «Название | Oppo K1», а слева идут labels полей."""
        col_counts: dict[int, int] = {}
        for row_cells in grid.values():
            for col, block in row_cells.items():
                if str(block.get("raw_content") or "").strip():
                    col_counts[col] = col_counts.get(col, 0) + 1
        if len(col_counts) != 2:
            return False
        left, right = sorted(col_counts)
        # Широкие «хвосты» — не attribute-list.
        wide_rows = 0
        for row_cells in grid.values():
            filled = sum(1 for block in row_cells.values() if str(block.get("raw_content") or "").strip())
            if filled > 2:
                wide_rows += 1
        if wide_rows >= 2:
            return False
        pairs, known_labels = self._collect_key_value_pairs(
            grid,
            left=left,
            right=right,
            row_numbers=sorted(grid),
            header_mapping=header_mapping,
            issues=issues,
        )
        if known_labels < 2:
            return False
        self._append_pivoted_product(result, pairs, header_mapping)
        return True

    def extract_labeled_rows(
        self, blocks: list[Any], header_mapping: dict[str, str] | None = None
    ) -> list[dict[str, Any]]:
        """Собирает по одной строке товара из блоков с строками «Поле: значение».

        Абзацы одного офисного файла (DOCX `paragraph=N`, PPTX `shape_text` одного слайда)
        описывают один товар по частям (`Артикул: …`, `Цена: …`, `Наименование: …`) и
        склеиваются в одну карточку. Новый товар начинается, когда в абзаце встречается
        другой идентификатор (SKU/модель/название). Блоки `document`/`pdf_page` остаются
        отдельными товарами, как и раньше.
        """
        rows: list[dict[str, Any]] = []
        for raw in blocks:
            block = _as_dict(raw)
            family = block.get("block_family")
            btype = block.get("block_type")
            if family != "text" and btype not in {"pdf_page", "paragraph", "document", "shape_text"}:
                continue
            if btype in {"document", "pdf_page"}:
                row = self._labeled_row_from_text(str(block.get("raw_content", "")), header_mapping)
                if row is not None:
                    rows.append(row)
                continue
            prefix = _labeled_group_prefix(str(block.get("source_locator", "")))
            labeled = self._labeled_fields(str(block.get("raw_content", "")), header_mapping)
            if not labeled:
                self._attach_unit_price(rows, prefix, str(block.get("raw_content", "")))
                continue
            current = rows[-1] if rows and prefix is not None and rows[-1].get("_group") == prefix else None
            if current is not None and not self._starts_new_product(current, labeled):
                _merge_labeled(current, labeled)
                continue
            row = dict(labeled)
            if any(row.get(field) for field in _IDENTITY_FIELDS):
                _attach_currency(row)
                if prefix is not None:
                    row["_group"] = prefix
                rows.append(row)
        for row in rows:
            row.pop("_group", None)
        return rows

    def _labeled_fields(self, text: str, header_mapping: dict[str, str] | None) -> dict[str, str]:
        """Поля «Подпись: значение» одного блока."""
        fields: dict[str, str] = {}
        for match in _TEXT_LINE_RE.finditer(text):
            label = match.group(1).strip()
            value = match.group(2).strip()
            if not label or not value:
                continue
            fields[self.map_header(label, header_mapping) or label] = value
        return fields

    def _labeled_row_from_text(self, text: str, header_mapping: dict[str, str] | None) -> dict[str, Any] | None:
        """Одна строка товара из самодостаточного блока `document`/`pdf_page`."""
        row = self._labeled_fields(text, header_mapping)
        if not any(row.get(field) for field in _IDENTITY_FIELDS):
            return None
        _attach_currency(row)
        return row

    @staticmethod
    def _starts_new_product(current: dict[str, Any], labeled: dict[str, str]) -> bool:
        """True, если подписанный абзац задаёт другой идентификатор уже открытого товара.

        Новый SKU/модель/название при уже заполненном своём поле — признак следующего
        товара в том же файле. Просто другое поле (`Наименование` после `Артикул`) —
        продолжение текущей карточки.
        """
        for field in _IDENTITY_FIELDS:
            value = labeled.get(field)
            existing = current.get(field)
            if value and existing and value != existing:
                return True
        return False

    @staticmethod
    def _attach_unit_price(rows: list[dict[str, Any]], prefix: str | None, text: str) -> None:
        """Дописывает цену из абзаца-продолжения (`100000 RUB`) к открытому товару."""
        if not rows or prefix is None or rows[-1].get("_group") != prefix:
            return
        stripped = text.strip()
        if not stripped or "\n" in stripped or _TEXT_LINE_RE.match(stripped):
            return
        if not _MONEY_TOKEN_RE.search(stripped) or parse_decimal_amount(stripped) is None:
            return
        target = rows[-1]
        if target.get("price"):
            return
        target["price"] = stripped
        _attach_currency(target)

    def _add_row(
        self,
        result: TableExtraction,
        row_cells: dict[int, dict[str, Any]],
        headers: dict[int, str],
        header_mapping: dict[str, str] | None,
        issues: list[dict[str, Any]],
        *,
        fallback_fields: dict[int, str] | None = None,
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
            mapped = self.map_header(header, header_mapping)
            if not mapped and fallback_fields and col in fallback_fields:
                mapped = fallback_fields[col]
            field = mapped or header
            row[field] = value
            locators[field] = str(block.get("source_locator"))
        if not row or self._is_repeated_header(row, header_mapping):
            return
        self._derive_title_from_description(row, locators)
        _attach_currency(row)
        _sync_derived_currency_locator(row, locators)
        result.rows.append(row)
        result.locators.append(locators)

    @staticmethod
    def _derive_title_from_description(row: dict[str, Any], locators: dict[str, str]) -> None:
        """Если нет title, но есть description/note — выделяет title до разделителя."""
        if row.get("title"):
            return
        desc_entry = next(
            (
                (k, str(v).strip())
                for k, v in row.items()
                if k.lower() in {"description", "note", "notes", "описание", "примечание", "комментарий"}
                and isinstance(v, str)
                and v.strip()
            ),
            None,
        )
        if desc_entry is None:
            return
        desc_key, raw_desc = desc_entry
        first_line = raw_desc.splitlines()[0].strip()
        title_part = _title_from_note(first_line)
        if not title_part:
            return
        row["title"] = title_part
        if desc_key in locators:
            locators["title"] = locators[desc_key]
        # Описание необязательно: полный текст заметки сохраняем, только если он не
        # совпадает с выведенным заголовком (иначе это дубль).
        if title_part == raw_desc.strip():
            row.pop("description", None)
            locators.pop("description", None)
        elif not row.get("description"):
            row["description"] = raw_desc
            if desc_key in locators:
                locators["description"] = locators[desc_key]

    def _is_repeated_header(self, row: dict[str, Any], header_mapping: dict[str, str] | None) -> bool:
        """Повтор шапки: значения снова выглядят как названия колонок (supplier_sku/name/…)."""
        if not row:
            return False
        matches = 0
        for field, value in row.items():
            text = str(value).strip()
            if not text:
                continue
            mapped = self.map_header(text, header_mapping)
            if (
                mapped == field
                or mapped is not None
                and text.casefold().replace(" ", "_")
                in {
                    field.casefold(),
                    str(mapped).casefold(),
                }
            ):
                matches += 1
            elif text.casefold() in {field.casefold(), "supplier_sku", "model_code", "name", "title", "price"}:
                matches += 1
        return matches >= max(2, (len(row) + 1) // 2)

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
                if field not in known_fields:
                    continue
                locator = locators.get(field) or next(iter(locators.values()), "")
                self._add_evidence(result, field, value, locator)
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
            return None if amount is None else format_money_amount(amount, None)
        return " ".join(raw.split()) or None
