"""Универсальный механизм шаблонов товаров, проверки характеристик и фиксации конфликтов по трёхуровневой серьёзности.

Уровни серьёзности совпадают с `ProcessingIssue.severity` и `quality/metrics.py`:
- `ERROR` — критичные проблемы (конфликт коммерческих/идентифицирующих полей, отсутствие обязательных полей шаблона);
- `WARNING` — требует внимания оператора (конфликт характеристик, отсутствие рекомендуемых полей шаблона);
- `INFO` — информационные наблюдения (например, дубликат строки с пустым полем при наличии заполненного значения).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.normalization import normalize_currency, normalize_model_code, parse_decimal_amount
from app.models import FieldReviewItem, PriceObservation, ProcessingIssue, Product, ProductCard

SEVERITY_ERROR = "ERROR"
SEVERITY_WARNING = "WARNING"
SEVERITY_INFO = "INFO"

_CRITICAL_FIELDS: frozenset[str] = frozenset(
    {"price_amount", "price_currency", "gtin", "source_product_code", "title_raw", "model_code"}
)
_CRITICAL_CONFLICT_TYPES: frozenset[str] = frozenset(
    {"GTIN_COLLISION", "CODE_COLLISION", "TITLE_CONFLICT", "INVALID_GTIN", "INVALID_PRICE", "INVALID_CURRENCY"}
)


@dataclass(frozen=True, slots=True)
class ProductFieldTemplate:
    """Шаблон ожидаемых полей и характеристик товара для категории."""

    category_code: str
    required_fields: tuple[str, ...]
    recommended_fields: tuple[str, ...]
    optional_fields: tuple[str, ...] = ()


# Базовый шаблон для всех товаров и специализированные шаблоны по категориям.
# Расширяется добавлением записей в словарь или из профиля контента.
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
    """Классифицирует любой конфликт структурирования по трёхуровневой шкале ERROR / WARNING / INFO."""
    ctype = str(conflict.get("type") or "").upper()
    field = str(conflict.get("field") or "").lower()
    values = conflict.get("values")

    if ctype in _CRITICAL_CONFLICT_TYPES:
        return SEVERITY_ERROR

    if ctype in {"VARIANT_FIELD_CONFLICT", "VARIANT_ATTRIBUTE_CONFLICT"}:
        # Одно пустое значение (например, промо-дубль без цены) → WARNING для критичных,
        # INFO для атрибутов; два разных непустых → ERROR для критичных, WARNING для атрибутов.
        non_empty = [v for v in (values or []) if v is not None and str(v).strip() != ""]
        both_non_empty = len(non_empty) >= 2
        if field in _CRITICAL_FIELDS:
            return SEVERITY_ERROR if both_non_empty else SEVERITY_WARNING
        return SEVERITY_WARNING if both_non_empty else SEVERITY_INFO

    if ctype == "ATTRIBUTE_CONFLICT":
        return SEVERITY_WARNING

    return SEVERITY_INFO


def _stringify_value(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def persist_price_observations(
    session: Session,
    *,
    job_id: UUID,
    document_id: UUID,
    rows: list[dict[str, Any]],
    products: list[Product],
) -> int:
    """Сохраняет все ценовые наблюдения из строк таблицы (включая дубликаты и пустые цены)."""
    by_model: dict[str, Product] = {}
    by_code: dict[str, Product] = {}
    for prod in products:
        if prod.manufacturer_model_code:
            by_model[normalize_model_code(prod.manufacturer_model_code) or prod.manufacturer_model_code] = prod
        if prod.source_product_code:
            by_code[prod.source_product_code.strip()] = prod

    created = 0
    for idx, row in enumerate(rows, start=1):
        has_price_col = "price" in row or "currency" in row
        if not has_price_col:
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


def persist_structuring_conflicts(
    session: Session,
    *,
    job_id: UUID,
    document_id: UUID,
    stage_run_id: UUID,
    conflicts: list[dict[str, Any]],
) -> int:
    """Сохраняет все конфликты структурирования в `ProcessingIssue` с трёхуровневой серьёзностью."""
    created = 0
    for conflict in conflicts:
        severity = classify_conflict_severity(conflict)
        ctype = str(conflict.get("type") or "STRUCTURING_CONFLICT")
        field = conflict.get("field")
        product_key = conflict.get("product") or conflict.get("code") or ""
        values = conflict.get("values")
        if values is not None:
            serialized_values = [str(v) if v is not None else None for v in values]
            msg = f"Конфликт поля '{field}' для {product_key}: {serialized_values}"
        else:
            msg = f"Проблема структурирования {ctype} для {product_key}"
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
                scope_type="product" if product_key else "document",
                severity=severity,
                code=ctype,
                message=msg[:1000],
                retryable=False,
                details=details,
            )
        )
        created += 1
    if created:
        session.flush()
    return created


def _field_present_on_card(product: Product, card: ProductCard, field_name: str) -> bool:
    """Проверяет, заполнено ли поле шаблона на товаре/карточке."""
    payload = card.payload or {}
    facts = payload.get("facts") or {}
    attrs = product.attributes or {}

    if field_name == "title":
        return bool(product.title_raw or product.title_normalized or facts.get("title"))
    if field_name == "price":
        price_obj = payload.get("price")
        has_payload_price = isinstance(price_obj, dict) and price_obj.get("amount") is not None
        return product.source_price_amount is not None or has_payload_price
    if field_name == "category":
        cat = payload.get("category")
        code = cat.get("code") if isinstance(cat, dict) else (card.category_code or product.category_code)
        return bool(code and str(code).upper() != "UNCATEGORIZED")
    if field_name == "brand":
        return bool(product.brand_name or facts.get("brand") or attrs.get("brand"))
    if field_name == "model_code":
        return bool(product.manufacturer_model_code or facts.get("model_code"))
    return bool(facts.get(field_name) or attrs.get(field_name))


def evaluate_cards_and_conflicts_for_review(
    session: Session,
    *,
    job_id: UUID,
    document_id: UUID,
    conflicts: list[dict[str, Any]],
) -> tuple[int, int]:
    """Проверяет карточки по шаблонам товаров и создаёт `ProcessingIssue` + `FieldReviewItem` для оператора."""
    cards = list(
        session.execute(
            select(ProductCard).where(ProductCard.processing_job_id == job_id, ProductCard.is_latest.is_(True))
        ).scalars()
    )
    if not cards:
        return 0, 0

    products_by_id: dict[UUID, Product] = {
        p.id: p for p in session.execute(select(Product).where(Product.processing_job_id == job_id)).scalars()
    }
    card_by_product_key: dict[str, ProductCard] = {}
    for card in cards:
        prod = products_by_id.get(card.product_id) if card.product_id else None
        if prod is None:
            continue
        if prod.manufacturer_model_code:
            card_by_product_key[f"model:{normalize_model_code(prod.manufacturer_model_code)}"] = card
        if prod.source_product_code:
            card_by_product_key[prod.source_product_code.strip()] = card

    issues_created = 0
    reviews_created = 0

    # 1. Создаём FieldReviewItem для всех конфликтов значений (цена, атрибуты, GTIN и т.д.)
    for conflict in conflicts:
        severity = classify_conflict_severity(conflict)
        if severity == SEVERITY_INFO:
            continue
        product_key = str(conflict.get("product") or "")
        code_key = str(conflict.get("code") or "")
        matched_card = card_by_product_key.get(product_key) or card_by_product_key.get(code_key)
        if matched_card is None:
            continue
        field = str(conflict.get("field") or conflict.get("type") or "field")
        values = conflict.get("values") or []
        candidate = next((str(v) for v in values[1:] if v is not None and str(v).strip()), None)
        vals_repr = [str(v) if v is not None else None for v in values]
        reason = f"[{severity}] {conflict.get('type')}: расхождение значений {vals_repr}"
        session.add(
            FieldReviewItem(
                processing_job_id=job_id,
                product_card_id=matched_card.id,
                target_field=field,
                status="PENDING",
                reason=reason[:500],
                candidate_value=candidate,
            )
        )
        reviews_created += 1

    # 2. Проверяем каждую карточку по шаблону её категории
    for card in cards:
        prod = products_by_id.get(card.product_id) if card.product_id else None
        if prod is None:
            continue
        cat_obj = (card.payload or {}).get("category")
        cat_code = cat_obj.get("code") if isinstance(cat_obj, dict) else card.category_code
        template = resolve_product_template(cat_code)
        prod_label = prod.manufacturer_model_code or prod.source_product_code or str(prod.id)

        for field_name in template.required_fields:
            if not _field_present_on_card(prod, card, field_name):
                msg_req = (
                    f"Отсутствует обязательное поле '{field_name}' (шаблон {template.category_code}) для {prod_label}"
                )
                details_req = {
                    "product_id": str(prod.id),
                    "card_id": str(card.id),
                    "field": field_name,
                    "template": template.category_code,
                }
                session.add(
                    ProcessingIssue(
                        processing_job_id=job_id,
                        source_document_id=document_id,
                        scope_type="product",
                        severity=SEVERITY_ERROR,
                        code=f"MISSING_REQUIRED_{field_name.upper()}",
                        message=msg_req,
                        retryable=False,
                        details=details_req,
                    )
                )
                reason_req = (
                    f"[{SEVERITY_ERROR}] Отсутствует обязательное поле "
                    f"'{field_name}' по шаблону {template.category_code}"
                )
                session.add(
                    FieldReviewItem(
                        processing_job_id=job_id,
                        product_card_id=card.id,
                        target_field=field_name,
                        status="PENDING",
                        reason=reason_req,
                        candidate_value=None,
                    )
                )
                issues_created += 1
                reviews_created += 1

        for field_name in template.recommended_fields:
            if not _field_present_on_card(prod, card, field_name):
                msg_rec = (
                    f"Отсутствует рекомендуемое поле '{field_name}' (шаблон {template.category_code}) для {prod_label}"
                )
                details_rec = {
                    "product_id": str(prod.id),
                    "card_id": str(card.id),
                    "field": field_name,
                    "template": template.category_code,
                }
                session.add(
                    ProcessingIssue(
                        processing_job_id=job_id,
                        source_document_id=document_id,
                        scope_type="product",
                        severity=SEVERITY_WARNING,
                        code=f"MISSING_RECOMMENDED_{field_name.upper()}",
                        message=msg_rec,
                        retryable=False,
                        details=details_rec,
                    )
                )
                issues_created += 1

    if issues_created or reviews_created:
        session.flush()
    return issues_created, reviews_created
