"""Связывание FieldEvidence со строками/товарами для показа источников в карточке.

Evidence извлекается по документу целиком (таблица или текст), поэтому после
`product_structuring` его нужно привязать к конкретным товарам: без привязки
`linked_entity_id` фильтр `sources_for_card` не относит источник к карточке.

Привязка идёт по `source_locator` блока-источника:
- строка таблицы (`row`/`cell`/`:row=N`) — сопоставляется с `row_indexes` товара;
- группа склейки офисного файла (`paragraph`/`slide`) — сопоставляется с группой товара;
- страница PDF/изображения — когда документ даёт один товар (или страница одна).

Если товар создан без `row_indexes` (VLM, ручные/старые записи), связь
восстанавливается по значениям полей: evidence с нормализованным значением,
совпадающим с фактом товара, привязывается к нему.
"""

from __future__ import annotations

from collections import defaultdict
import re
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.normalization import format_money_amount
from app.logging_config import get_logger
from app.models import FieldEvidence, Product

logger = get_logger(__name__)

_ROW_LOCATOR_RE = re.compile(r"(?:row|cell)\s*=\s*(?:[A-Za-z]+)?(\d+)", re.IGNORECASE)
_PAGE_LOCATOR_RE = re.compile(r"(?:page|slide)\s*=\s*(\d+)", re.IGNORECASE)
_PARAGRAPH_LOCATOR_RE = re.compile(r"^(?P<doc>.+?):paragraph=\d+$", re.IGNORECASE)
_SLIDE_LOCATOR_RE = re.compile(r"^(?P<doc>.+?):slide=(?P<num>\d+)", re.IGNORECASE)


def _norm_value(value: Any) -> str:
    """Нормализованное значение для сопоставления фактов с evidence."""
    if value is None:
        return ""
    return " ".join(str(value).replace("\u00a0", " ").split()).casefold()


def _row_index(locator: str | None) -> int | None:
    """Номер строки таблицы из локатора блока/evidence."""
    if not locator:
        return None
    match = _ROW_LOCATOR_RE.search(locator)
    return int(match.group(1)) if match else None


def _page_number(locator: str | None) -> int | None:
    """Номер страницы/слайда из локатора."""
    if not locator:
        return None
    match = _PAGE_LOCATOR_RE.search(locator)
    return int(match.group(1)) if match else None


def _group_key(locator: str | None) -> str | None:
    """Группа склейки офисного файла: `paragraph:<doc>` или `slide:<doc>:<n>`."""
    if not locator:
        return None
    match = _PARAGRAPH_LOCATOR_RE.match(locator)
    if match:
        return f"paragraph:{match.group('doc')}"
    match = _SLIDE_LOCATOR_RE.match(locator)
    if match:
        return f"slide:{match.group('doc')}:{match.group('num')}"
    return None


def _product_identity_values(product: Product) -> set[str]:
    """Нормализованные сильные идентификаторы товара."""
    values = {
        _norm_value(product.source_product_code),
        _norm_value(product.manufacturer_model_code),
        _norm_value(product.gtin),
        _norm_value(product.title_raw),
        _norm_value(product.title_normalized),
    }
    meta = product.source_metadata_raw or {}
    filename_sku = meta.get("filename_sku")
    if isinstance(filename_sku, str):
        values.add(_norm_value(filename_sku))
    values.discard("")
    return values


def _product_row_indexes(product: Product) -> set[int]:
    """Индексы строк таблицы, из которых собран товар."""
    meta = product.source_metadata_raw or {}
    rows = meta.get("row_indexes")
    if not isinstance(rows, list):
        return set()
    return {row for row in rows if isinstance(row, int)}


def _single_owner(owners: dict[UUID, set[str]], key: str) -> UUID | None:
    """Единственный товар-владелец ключа; неоднозначность даёт None."""
    matched = [product_id for product_id, keys in owners.items() if key in keys]
    return matched[0] if len(matched) == 1 else None


def _owner_by_row(products: list[Product]) -> dict[UUID, set[str]]:
    return {product.id: {f"row:{i}" for i in _product_row_indexes(product)} for product in products}


def _row_owner_by_title(
    products: list[Product],
    evidences: list[FieldEvidence],
) -> dict[UUID, set[str]]:
    """Владельцы строк по совпадению title-evidence — fallback для строк без row_indexes."""
    owners: dict[UUID, set[str]] = defaultdict(set)
    by_value: dict[str, list[Product]] = defaultdict(list)
    for product in products:
        for value in _product_identity_values(product):
            by_value[value].append(product)
    for evidence in evidences:
        if evidence.target_field != "title":
            continue
        row = _row_index(evidence.source_locator)
        if row is None:
            continue
        value = _norm_value(evidence.normalized_candidate or evidence.raw_value)
        candidates = by_value.get(value, [])
        if len(candidates) == 1:
            owners[candidates[0].id].add(f"row:{row}")
    return owners


def _owner_by_group(products: list[Product]) -> dict[UUID, set[str]]:
    """Товар → группа абзацев/слайда из его `source_locator`."""
    owners: dict[UUID, set[str]] = defaultdict(set)
    for product in products:
        meta = product.source_metadata_raw or {}
        key = _group_key(str(meta.get("source_locator") or ""))
        if key:
            owners[product.id].add(key)
    return owners


def _product_fact_values(product: Product) -> dict[str, set[str]]:
    """Нормализованные значения полей товара по каноническим именам."""
    facts: dict[str, set[str]] = defaultdict(set)
    raw = {
        "title": product.title_raw or product.title_normalized,
        "source_product_code": product.source_product_code,
        "model_code": product.manufacturer_model_code,
        "gtin": product.gtin,
        "price": format_money_amount(product.source_price_amount, product.source_price_currency)
        if product.source_price_amount is not None
        else None,
        "currency": product.source_price_currency,
        "brand": product.brand_name,
    }
    for key, value in raw.items():
        normalized = _norm_value(value)
        if normalized:
            facts[key].add(normalized)
    attrs = product.attributes if isinstance(product.attributes, dict) else {}
    for key, value in attrs.items():
        if key.startswith("_") or value is None:
            continue
        normalized = _norm_value(value)
        if normalized:
            facts[key].add(normalized)
    return facts


def _owner_by_values(
    products: list[Product],
    evidences: list[FieldEvidence],
) -> dict[UUID, set[str]]:
    """Товар → ключи полей (`field:<target>:<value>`), совпавшие с его фактами.

    Fallback для legacy-записей без row_indexes/групп: evidence title/price/SKU
    сопоставляется со значениями полей товара.
    """
    owners: dict[UUID, set[str]] = defaultdict(set)
    for product in products:
        fact_values = _product_fact_values(product)
        for field_name, values in fact_values.items():
            for value in values:
                owners[product.id].add(f"field:{field_name}:{value}")
    return owners


def _field_key(evidence: FieldEvidence) -> str | None:
    """Ключ совпадения evidence по полю и нормализованному значению."""
    field_name = (evidence.target_field or "").strip().lower()
    if not field_name:
        return None
    value = _norm_value(evidence.normalized_candidate or evidence.raw_value)
    if not value:
        return None
    return f"field:{field_name}:{value}"


def _owner_by_page(products: list[Product], docs_count: int) -> dict[UUID, set[str]]:
    """Товар → страница/единственный товар документа.

    Если в задаче один документ и один товар — все его page-evidence принадлежат ему.
    Когда страниц/товаров несколько, страница должна оставаться однозначной.
    """
    owners: dict[UUID, set[str]] = defaultdict(set)
    by_page: dict[int, list[UUID]] = defaultdict(list)
    for product in products:
        meta = product.source_metadata_raw or {}
        page = meta.get("page_number")
        if isinstance(page, int):
            by_page[page].append(product.id)
        elif docs_count == 1 and len(products) == 1:
            owners[product.id].add("page:*")
    for page, product_ids in by_page.items():
        if len(product_ids) == 1:
            owners[product_ids[0]].add(f"page:{page}")
    return owners


def link_evidence_to_products(session: Session, *, job_id: UUID) -> int:
    """Проставляет `linked_entity_id`/`linked_entity_type` у evidence по владельцу.

    Неоднозначные evidence остаются `UNLINKED` и отсекаются в API.
    """
    products = list(
        session.execute(
            select(Product).where(Product.processing_job_id == job_id).order_by(Product.created_at)
        ).scalars()
    )
    if not products:
        return 0
    evidences = list(
        session.execute(
            select(FieldEvidence).where(
                FieldEvidence.processing_job_id == job_id,
                FieldEvidence.linked_entity_id.is_(None),
                FieldEvidence.source_type.in_(["SOURCE_DOCUMENT", "VLM"]),
            )
        ).scalars()
    )
    if not evidences:
        return 0

    row_owners = _owner_by_row(products)
    if not any(row_owners.values()):
        row_owners = _row_owner_by_title(products, evidences)
    group_owners = _owner_by_group(products)
    doc_count = len({ev.source_document_id for ev in evidences if ev.source_document_id is not None})
    page_owners = _owner_by_page(products, doc_count)
    universal_page_owner = _single_owner(page_owners, "page:*")
    value_owners = _owner_by_values(products, evidences)

    linked = 0
    for evidence in evidences:
        locator = evidence.source_locator
        owner: UUID | None = None
        row = _row_index(locator)
        if row is not None:
            owner = _single_owner(row_owners, f"row:{row}")
        if owner is None:
            group = _group_key(locator)
            if group is not None:
                owner = _single_owner(group_owners, group)
        if owner is None:
            page = _page_number(locator)
            if page is not None:
                owner = _single_owner(page_owners, f"page:{page}")
            if owner is None:
                owner = universal_page_owner
        if owner is None:
            key = _field_key(evidence)
            if key is not None:
                owner = _single_owner(value_owners, key)
        if owner is None:
            continue
        evidence.linked_entity_id = owner
        evidence.linked_entity_type = "product"
        linked += 1
    if linked:
        session.flush()
        logger.info("evidence_linked_to_products", job_id=str(job_id), linked=linked, evidence_total=len(evidences))
    return linked


def link_evidence_for_card(session: Session, card: Any) -> int:
    """Досвязывает evidence задачи для уже существующей карточки (legacy-задачи).

    Безопасно вызывается на чтении: если у карточки нет товара или у job один
    документ/товар, связь восстанавливается по локатору и значениям фактов.
    """
    job_id = getattr(card, "processing_job_id", None)
    if job_id is None:
        return 0
    return link_evidence_to_products(session, job_id=job_id)


__all__ = [
    "_group_key",
    "_norm_value",
    "_page_number",
    "_row_index",
    "link_evidence_for_card",
    "link_evidence_to_products",
]
