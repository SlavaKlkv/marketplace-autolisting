"""Централизованный анализ аномалий товаров для всех форматов на базе единой схемы `ambiguities`.

Все форматы (CSV, XLSX, PDF, VLM, DOCX, изображения) после `product_structuring` и `product_matching`
проходят через этот модуль:
- определение шаблона ожидаемых полей товара по категории (`ProductFieldTemplate`);
- выявление противоречий, неполноты и неоднозначностей в едином формате `ambiguities`
  (`severity`: `blocking` | `advisory`, поля: `category`, `field`, `question`, `severity`, `options`, `default_choice`);
- сохранение ценовых наблюдений (`PriceObservation`);
- единый маппинг серьёзности в `ProcessingIssue` (`blocking` → `ERROR`, `advisory` → `WARNING`).

`FieldReviewItem` создаются централизованно в `cards.py` (`_create_ambiguity_review_items`) из
`product.attributes["ambiguities"]` только для actionable-кандидатов (есть значение или
варианты). Голые «missing required» остаются в `ProcessingIssue` / readiness.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.normalization import normalize_currency, normalize_model_code, parse_decimal_amount
from app.models import PriceObservation, ProcessingIssue, Product

# Канонические уровни серьёзности (единые с VLM `ambiguities` из `app.providers.vlm.parsing`)
SEVERITY_BLOCKING = "blocking"
SEVERITY_ADVISORY = "advisory"

_ISSUE_SEVERITY_MAP: dict[str, str] = {
    SEVERITY_BLOCKING: "ERROR",
    SEVERITY_ADVISORY: "WARNING",
}

_CRITICAL_FIELDS: frozenset[str] = frozenset(
    {"price_amount", "price_currency", "gtin", "source_product_code", "title_raw", "model_code"}
)
_CRITICAL_CONFLICT_TYPES: frozenset[str] = frozenset(
    {"GTIN_COLLISION", "CODE_COLLISION", "TITLE_CONFLICT", "INVALID_GTIN", "INVALID_PRICE", "INVALID_CURRENCY"}
)
# Поля, которые никогда не должны обогащаться из внешних источников
NON_ENRICHABLE_FIELDS: frozenset[str] = frozenset(
    {"price", "price_amount", "price_currency", "stock", "quantity", "inventory"}
)


@dataclass(frozen=True, slots=True)
class ProductFieldTemplate:
    """Шаблон ожидаемых полей товара для категории."""

    category_code: str
    required_fields: tuple[str, ...]
    recommended_fields: tuple[str, ...]
    optional_fields: tuple[str, ...] = ()


_DEFAULT_TEMPLATE = ProductFieldTemplate(
    category_code="DEFAULT",
    required_fields=("title", "price"),
    recommended_fields=("category", "brand"),
    optional_fields=("unit", "gtin", "color", "material"),
)

_CATEGORY_TEMPLATES: dict[str, ProductFieldTemplate] = {
    "ELECTRONICS.DEVICES": ProductFieldTemplate(
        category_code="ELECTRONICS.DEVICES",
        required_fields=("title", "price"),
        recommended_fields=("brand", "model_code"),
        optional_fields=("color", "warranty", "unit"),
    ),
    "HOME.APPLIANCES": ProductFieldTemplate(
        category_code="HOME.APPLIANCES",
        required_fields=("title", "price"),
        recommended_fields=("brand", "model_code"),
        optional_fields=("color", "material", "power"),
    ),
    "HOME.KITCHENWARE": ProductFieldTemplate(
        category_code="HOME.KITCHENWARE",
        required_fields=("title", "price"),
        recommended_fields=("material",),
        optional_fields=("color", "volume", "unit"),
    ),
    "TOOLS.HARDWARE": ProductFieldTemplate(
        category_code="TOOLS.HARDWARE",
        required_fields=("title", "price"),
        recommended_fields=("model_code",),
        optional_fields=("material", "unit"),
    ),
    "SPORTS.OUTDOOR": ProductFieldTemplate(
        category_code="SPORTS.OUTDOOR",
        required_fields=("title", "price"),
        recommended_fields=("material",),
        optional_fields=("color", "size", "unit"),
    ),
    "ACCESSORIES.BAGS_WATCHES": ProductFieldTemplate(
        category_code="ACCESSORIES.BAGS_WATCHES",
        required_fields=("title", "price"),
        recommended_fields=("material", "color"),
        optional_fields=("size", "unit"),
    ),
}


def resolve_product_template(category_code: str | None) -> ProductFieldTemplate:
    """Возвращает шаблон ожидаемых полей для категории (или базовый шаблон)."""
    if category_code and category_code in _CATEGORY_TEMPLATES:
        return _CATEGORY_TEMPLATES[category_code]
    return _DEFAULT_TEMPLATE


def classify_conflict_severity(conflict: dict[str, Any]) -> str:
    """Классифицирует конфликт по единой шкале `blocking` / `advisory`."""
    ctype = str(conflict.get("type") or "").upper()
    field = str(conflict.get("field") or "").lower()
    values = conflict.get("values")

    if ctype in _CRITICAL_CONFLICT_TYPES:
        return SEVERITY_BLOCKING

    if ctype in {"VARIANT_FIELD_CONFLICT", "VARIANT_ATTRIBUTE_CONFLICT"}:
        non_empty = [v for v in (values or []) if v is not None and str(v).strip() != ""]
        both_non_empty = len(non_empty) >= 2
        if field in _CRITICAL_FIELDS and both_non_empty:
            return SEVERITY_BLOCKING
        return SEVERITY_ADVISORY

    return SEVERITY_ADVISORY


def _stringify_value(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _append_ambiguity(product: Product, entry: dict[str, Any]) -> bool:
    """Добавляет запись в `product.attributes['ambiguities']` с дедупликацией."""
    attrs = dict(product.attributes or {})
    existing = list(attrs.get("ambiguities") or [])
    dedup_key = (
        str(entry.get("category") or "").lower(),
        str(entry.get("field") or "").lower(),
        str(entry.get("question") or "").lower(),
    )
    for item in existing:
        if not isinstance(item, dict):
            continue
        item_key = (
            str(item.get("category") or "").lower(),
            str(item.get("field") or "").lower(),
            str(item.get("question") or "").lower(),
        )
        if item_key == dedup_key:
            return False
    existing.append(entry)
    attrs["ambiguities"] = existing
    product.attributes = attrs
    return True


def _field_present_on_product(product: Product, field_name: str, *, category_code: str | None = None) -> bool:
    """Проверяет, заполнено ли поле шаблона на товаре."""
    attrs = product.attributes or {}
    if field_name == "title":
        return bool(product.title_raw or product.title_normalized)
    if field_name == "price":
        return product.source_price_amount is not None
    if field_name == "category":
        code = category_code or product.category_code
        return bool(code and str(code).upper() != "UNCATEGORIZED")
    if field_name == "brand":
        return bool(product.brand_name or attrs.get("brand"))
    if field_name == "model_code":
        return bool(product.manufacturer_model_code)
    return bool(attrs.get(field_name))


def missing_template_fields(
    product: Product,
    *,
    category_code: str | None = None,
) -> tuple[list[str], list[str]]:
    """Возвращает `(missing_blocking, missing_advisory)` по шаблону категории товара."""
    template = resolve_product_template(category_code or product.category_code)
    missing_blocking = [
        f for f in template.required_fields if not _field_present_on_product(product, f, category_code=category_code)
    ]
    missing_advisory = [
        f for f in template.recommended_fields if not _field_present_on_product(product, f, category_code=category_code)
    ]
    return missing_blocking, missing_advisory


def persist_price_observations(
    session: Session,
    *,
    job_id: UUID,
    document_id: UUID,
    rows: list[dict[str, Any]],
    products: list[Product],
) -> int:
    """Сохраняет все ценовые наблюдения из строк (включая дубликаты и пустые цены)."""
    by_model: dict[str, Product] = {}
    by_code: dict[str, Product] = {}
    for prod in products:
        if prod.manufacturer_model_code:
            by_model[normalize_model_code(prod.manufacturer_model_code) or prod.manufacturer_model_code] = prod
        if prod.source_product_code:
            by_code[prod.source_product_code.strip()] = prod

    created = 0
    for idx, row in enumerate(rows, start=1):
        if "price" not in row and "currency" not in row:
            continue
        model_norm = normalize_model_code(row.get("model_code"))
        code_raw = _stringify_value(row.get("source_product_code"))
        linked = (by_model.get(model_norm) if model_norm else None) or (by_code.get(code_raw) if code_raw else None)
        raw_price = _stringify_value(row.get("price"))
        amount = parse_decimal_amount(raw_price) if raw_price else None
        currency = normalize_currency(row.get("currency")) if row.get("currency") else None
        note_text = _stringify_value(row.get("note") or row.get("description"))
        raw_text = f"{raw_price or 'EMPTY'} {currency or ''}".strip()
        if note_text:
            raw_text = f"{raw_text} | {note_text[:200]}"
        session.add(
            PriceObservation(
                processing_job_id=job_id,
                source_document_id=document_id,
                linked_product_id=linked.id if linked is not None else None,
                amount=amount,
                currency_code=currency,
                price_qualifier=_stringify_value(row.get("price_qualifier")),
                price_basis=_stringify_value(row.get("price_basis")),
                scope_confirmed=amount is not None,
                raw_text=raw_text[:500],
                source_locator=f"row={idx}",
            )
        )
        created += 1
    if created:
        session.flush()
    return created


def _record_conflict_anomaly(
    session: Session,
    *,
    job_id: UUID,
    document_id: UUID,
    stage_run_id: UUID | None,
    conflict: dict[str, Any],
    by_key: dict[str, Product],
) -> None:
    """Записывает один structuring-конфликт в ambiguities и ProcessingIssue."""
    severity = classify_conflict_severity(conflict)
    issue_severity = _ISSUE_SEVERITY_MAP[severity]
    ctype = str(conflict.get("type") or "STRUCTURING_CONFLICT")
    field = str(conflict.get("field") or ctype.lower())
    product_key = str(conflict.get("product") or "")
    code_key = str(conflict.get("code") or "")
    values = conflict.get("values") or []
    options = [str(v) for v in values if v is not None and str(v).strip()]
    default_choice = options[0] if options else None
    question = (
        f"Расхождение значения поля '{field}': {', '.join(options)}"
        if options
        else f"Обнаружена аномалия {ctype} для поля '{field}'"
    )
    target_prod = by_key.get(product_key) or by_key.get(code_key)
    if target_prod is not None:
        category = "price_unit_or_scope" if "price" in field else "variant_attribution"
        _append_ambiguity(
            target_prod,
            {
                "category": category,
                "field": field,
                "question": question,
                "severity": severity,
                "options": options,
                "default_choice": default_choice,
            },
        )
    details: dict[str, Any] = {}
    for k, v in conflict.items():
        if isinstance(v, list):
            details[k] = [str(item) if item is not None else None for item in v]
        else:
            details[k] = str(v) if v is not None else None
    session.add(
        ProcessingIssue(
            processing_job_id=job_id,
            source_document_id=document_id,
            stage_run_id=stage_run_id,
            scope_type="product" if target_prod is not None else "document",
            severity=issue_severity,
            code=ctype,
            message=question[:1000],
            retryable=False,
            details=details,
        )
    )


def _record_template_gaps(
    session: Session,
    *,
    job_id: UUID,
    document_id: UUID,
    stage_run_id: UUID | None,
    prod: Product,
) -> int:
    """Записывает в issues пробелы товара по шаблону категории; возвращает число issues."""
    template = resolve_product_template(prod.category_code)
    missing_blocking, missing_advisory = missing_template_fields(prod, category_code=prod.category_code)
    prod_label = prod.manufacturer_model_code or prod.source_product_code or str(prod.id)
    created = 0
    for field_name in missing_blocking:
        question = f"Отсутствует обязательное поле '{field_name}' (шаблон {template.category_code})"
        _append_ambiguity(
            prod,
            {
                "category": "price_unit_or_scope" if field_name == "price" else "term_ambiguity",
                "field": field_name,
                "question": question,
                "severity": SEVERITY_BLOCKING,
                "options": [],
                "default_choice": None,
            },
        )
        session.add(
            ProcessingIssue(
                processing_job_id=job_id,
                source_document_id=document_id,
                stage_run_id=stage_run_id,
                scope_type="product",
                severity=_ISSUE_SEVERITY_MAP[SEVERITY_BLOCKING],
                code=f"MISSING_REQUIRED_{field_name.upper()}",
                message=f"{question} для {prod_label}",
                retryable=False,
                details={"product_id": str(prod.id), "field": field_name, "template": template.category_code},
            )
        )
        created += 1
    for field_name in missing_advisory:
        session.add(
            ProcessingIssue(
                processing_job_id=job_id,
                source_document_id=document_id,
                stage_run_id=stage_run_id,
                scope_type="product",
                severity=_ISSUE_SEVERITY_MAP[SEVERITY_ADVISORY],
                code=f"MISSING_RECOMMENDED_{field_name.upper()}",
                message=(
                    f"Отсутствует рекомендуемое поле '{field_name}' (шаблон {template.category_code}) для {prod_label}"
                ),
                retryable=False,
                details={"product_id": str(prod.id), "field": field_name, "template": template.category_code},
            )
        )
        created += 1
    return created


def analyze_job_anomalies(
    session: Session,
    *,
    job_id: UUID,
    document_id: UUID,
    stage_run_id: UUID | None = None,
    conflicts: list[dict[str, Any]] | None = None,
) -> int:
    """Единый централизованный анализ аномалий всех товаров задачи (для любых форматов).

    Преобразует конфликты структурирования и пробелы по шаблону товара в канонические
    записи `product.attributes["ambiguities"]` (`blocking` | `advisory`) и соответствующие
    `ProcessingIssue` (`ERROR` | `WARNING`).
    """
    products = list(session.execute(select(Product).where(Product.processing_job_id == job_id)).scalars())
    if not products:
        return 0

    by_key: dict[str, Product] = {}
    for prod in products:
        if prod.manufacturer_model_code:
            by_key[f"model:{normalize_model_code(prod.manufacturer_model_code)}"] = prod
        if prod.source_product_code:
            by_key[prod.source_product_code.strip()] = prod

    issues_created = 0
    # 1. Конфликты структурирования (дубликаты, расхождение цен/атрибутов, коллизии ключей)
    for conflict in conflicts or []:
        _record_conflict_anomaly(
            session,
            job_id=job_id,
            document_id=document_id,
            stage_run_id=stage_run_id,
            conflict=conflict,
            by_key=by_key,
        )
        issues_created += 1
    # 2. Проверка каждого товара по шаблону категории (неполнота)
    for prod in products:
        issues_created += _record_template_gaps(
            session, job_id=job_id, document_id=document_id, stage_run_id=stage_run_id, prod=prod
        )
    if issues_created:
        session.flush()
    return issues_created
