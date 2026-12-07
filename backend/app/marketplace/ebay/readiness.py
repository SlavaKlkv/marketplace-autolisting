"""`eBay Listing Readiness`: чистые проверки черновика до публикации.

Функция `check_readiness` не делает сетевых вызовов: данные площадки (обязательные aspects, policies,
locations) приходят в `ReadinessContext`. Если часть контекста не загружена (`None`), соответствующая
проверка пропускается, а отчёт помечается как локальный (`checked_remote=False`).
Блокирующие замечания (обязательные атрибуты, policies, цена, версия/fingerprint) запрещают публикацию.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
import re

from app.marketplace.base import (
    IssueSeverity,
    ListingDraft,
    MarketplaceErrorCode,
    ReadinessIssue,
    ReadinessReport,
    compute_fingerprint,
)
from app.marketplace.ebay.media import build_manifest, validate_manifest

SKU_RE = re.compile(r"^[A-Za-z0-9_-]{1,50}$")
MAX_TITLE_LENGTH = 80
MARKETPLACE_CURRENCY = {
    "EBAY_US": "USD",
    "EBAY_GB": "GBP",
    "EBAY_DE": "EUR",
    "EBAY_FR": "EUR",
    "EBAY_IT": "EUR",
    "EBAY_ES": "EUR",
    "EBAY_AU": "AUD",
}


@dataclass(frozen=True, slots=True)
class AspectSpec:
    """Описание aspect категории из Taxonomy API (`get_item_aspects_for_category`)."""

    name: str
    required: bool = False
    mode: str = "FREE_TEXT"  # FREE_TEXT | SELECTION_ONLY
    cardinality: str = "SINGLE"  # SINGLE | MULTI
    allowed_values: tuple[str, ...] = ()
    enabled_for_variations: bool = False


@dataclass(slots=True)
class ReadinessContext:
    """Данные площадки для проверки; `None` означает «не загружено»."""

    required_aspects: list[AspectSpec] | None = None
    fulfillment_policy_ids: set[str] | None = None
    payment_policy_ids: set[str] | None = None
    return_policy_ids: set[str] | None = None
    location_keys: set[str] | None = None
    now: datetime | None = None
    min_media_remaining_seconds: int = 900
    extra_issues: list[ReadinessIssue] = field(default_factory=list)

    @property
    def has_remote_data(self) -> bool:
        """Загружена ли хотя бы часть данных площадки."""
        return any(
            value is not None
            for value in (
                self.required_aspects,
                self.fulfillment_policy_ids,
                self.payment_policy_ids,
                self.return_policy_ids,
                self.location_keys,
            )
        )


def _issue(code: str, message: str, field_name: str | None = None, *, warning: bool = False) -> ReadinessIssue:
    return ReadinessIssue(
        code=code,
        message=message,
        field=field_name,
        severity=IssueSeverity.WARNING if warning else IssueSeverity.BLOCKING,
    )


def _check_price(
    price: Decimal | None, confirmed: bool, currency: str, field_name: str, marketplace_id: str
) -> list[ReadinessIssue]:
    issues: list[ReadinessIssue] = []
    if price is None:
        return [_issue("PRICE_MISSING", "Не задана цена продажи.", field_name)]
    if not confirmed:
        issues.append(
            _issue("PRICE_NOT_CONFIRMED", "Цена продажи должна быть явно подтверждена пользователем.", field_name)
        )
    if not price.is_finite() or price <= 0 or int(price.as_tuple().exponent) < -2:
        issues.append(
            _issue("PRICE_INVALID", "Цена должна быть положительной, не более 2 знаков после запятой.", field_name)
        )
    if not re.fullmatch(r"[A-Z]{3}", currency):
        issues.append(_issue("CURRENCY_INVALID", "Код валюты должен быть ISO 4217 (например, USD).", "currency"))
    else:
        expected = MARKETPLACE_CURRENCY.get(marketplace_id)
        if expected and expected != currency:
            issues.append(_issue("CURRENCY_MISMATCH", f"Для {marketplace_id} ожидается валюта {expected}.", "currency"))
    return issues


def _check_aspects(draft: ListingDraft, specs: list[AspectSpec]) -> list[ReadinessIssue]:
    issues: list[ReadinessIssue] = []
    varies = {name.lower() for name in draft.varies_by}
    for spec in specs:
        lowered = spec.name.lower()
        if lowered in varies:
            sources = [(variant.sku, variant.aspects) for variant in draft.variants]
        else:
            sources = [(draft.sku, draft.aspects)]
        for owner, aspects in sources:
            values = next((vals for name, vals in aspects.items() if name.lower() == lowered), [])
            values = [value for value in values if str(value).strip()]
            field_name = f"aspects.{spec.name}"
            if not values:
                if spec.required:
                    issues.append(
                        _issue(
                            "ASPECT_MISSING", f"Не заполнен обязательный aspect {spec.name!r} ({owner}).", field_name
                        )
                    )
                continue
            if spec.cardinality == "SINGLE" and len(values) > 1:
                issues.append(
                    _issue("ASPECT_CARDINALITY", f"Aspect {spec.name!r} допускает одно значение.", field_name)
                )
            if spec.mode == "SELECTION_ONLY" and spec.allowed_values:
                allowed = {value.lower() for value in spec.allowed_values}
                bad = [value for value in values if value.lower() not in allowed]
                if bad:
                    issues.append(
                        _issue(
                            "ASPECT_VALUE_INVALID", f"Недопустимые значения {bad} для aspect {spec.name!r}.", field_name
                        )
                    )
    for name in draft.varies_by:
        found = next((item for item in specs if item.name.lower() == name.lower()), None)
        if found is not None and not found.enabled_for_variations:
            issues.append(
                _issue("ASPECT_NOT_FOR_VARIATIONS", f"Aspect {name!r} нельзя использовать для вариаций.", "varies_by")
            )
    return issues


def _check_variations(draft: ListingDraft) -> list[ReadinessIssue]:
    issues: list[ReadinessIssue] = []
    if len(draft.variants) < 2:
        issues.append(_issue("VARIANTS_TOO_FEW", "Для вариативного листинга нужно минимум 2 варианта.", "variants"))
    if not draft.varies_by:
        issues.append(_issue("VARIES_BY_MISSING", "Не заданы aspects, по которым различаются варианты.", "varies_by"))
    unknown = set(draft.aspects_image_varies_by) - set(draft.varies_by)
    if unknown:
        issues.append(
            _issue(
                "IMAGE_VARIES_BY_INVALID",
                f"aspectsImageVariesBy вне varies_by: {sorted(unknown)}.",
                "aspects_image_varies_by",
            )
        )
    seen_skus: set[str] = set()
    seen_combos: set[tuple[tuple[str, ...], ...]] = set()
    if draft.sku in {variant.sku for variant in draft.variants}:
        issues.append(_issue("SKU_CONFLICT", "Ключ группы не должен совпадать с SKU варианта.", "sku"))
    for index, variant in enumerate(draft.variants):
        prefix = f"variants[{index}]"
        if not SKU_RE.match(variant.sku):
            issues.append(
                _issue(
                    "SKU_INVALID", f"SKU {variant.sku!r}: до 50 символов, A-Z, a-z, 0-9, '-' и '_'.", f"{prefix}.sku"
                )
            )
        if variant.sku in seen_skus:
            issues.append(_issue("SKU_DUPLICATE", f"Повторяющийся SKU {variant.sku!r}.", f"{prefix}.sku"))
        seen_skus.add(variant.sku)
        if variant.quantity < 1:
            issues.append(_issue("QUANTITY_INVALID", "Количество варианта должно быть >= 1.", f"{prefix}.quantity"))
        price = variant.price if variant.price is not None else draft.price
        confirmed = variant.price_confirmed if variant.price is not None else draft.price_confirmed
        issues.extend(_check_price(price, confirmed, draft.currency, f"{prefix}.price", draft.marketplace_id))
        lowered = {name.lower(): [v for v in vals if str(v).strip()] for name, vals in variant.aspects.items()}
        combo: list[tuple[str, ...]] = []
        for name in draft.varies_by:
            values = lowered.get(name.lower(), [])
            if not values:
                issues.append(
                    _issue(
                        "VARIANT_ASPECT_MISSING",
                        f"У варианта {variant.sku!r} нет значения {name!r}.",
                        f"{prefix}.aspects",
                    )
                )
            combo.append(tuple(values))
        key = tuple(combo)
        if key in seen_combos:
            issues.append(
                _issue(
                    "VARIANT_COMBINATION_DUPLICATE",
                    f"Комбинация вариаций {variant.sku!r} повторяется.",
                    f"{prefix}.aspects",
                )
            )
        seen_combos.add(key)
    return issues


def _check_policies(draft: ListingDraft, ctx: ReadinessContext) -> list[ReadinessIssue]:
    issues: list[ReadinessIssue] = []
    checks = (
        ("fulfillment_policy_id", draft.policies.fulfillment_policy_id, ctx.fulfillment_policy_ids, "fulfillment"),
        ("payment_policy_id", draft.policies.payment_policy_id, ctx.payment_policy_ids, "payment"),
        ("return_policy_id", draft.policies.return_policy_id, ctx.return_policy_ids, "return"),
    )
    for name, value, known, label in checks:
        field_name = f"policies.{name}"
        if not value:
            issues.append(_issue("POLICY_MISSING", f"Не задана {label} policy.", field_name))
        elif known is not None and value not in known:
            issues.append(_issue("POLICY_NOT_FOUND", f"{label} policy {value!r} не найдена у продавца.", field_name))
    if not draft.merchant_location_key:
        issues.append(
            _issue("LOCATION_MISSING", "Не задан merchantLocationKey (inventory location).", "merchant_location_key")
        )
    elif ctx.location_keys is not None and draft.merchant_location_key not in ctx.location_keys:
        issues.append(
            _issue("LOCATION_NOT_FOUND", "Inventory location не найдена у продавца.", "merchant_location_key")
        )
    return issues


def check_readiness(
    draft: ListingDraft, ctx: ReadinessContext | None = None, *, current_card_version: int | None = None
) -> ReadinessReport:
    """Проверяет черновик: структура, цена, медиа, версия/fingerprint, policies и обязательные aspects."""
    context = ctx or ReadinessContext()
    issues: list[ReadinessIssue] = list(context.extra_issues)

    fingerprint = compute_fingerprint(draft)
    if current_card_version is not None and draft.card_version != current_card_version:
        issues.append(
            _issue(
                MarketplaceErrorCode.VERSION_CONFLICT.value,
                f"Версия карточки устарела: в черновике {draft.card_version}, актуальная {current_card_version}.",
                "card_version",
            )
        )
    if not draft.approved_fingerprint:
        issues.append(_issue("FINGERPRINT_MISSING", "Нет согласованного fingerprint карточки.", "approved_fingerprint"))
    elif draft.approved_fingerprint != fingerprint:
        issues.append(
            _issue(
                MarketplaceErrorCode.FINGERPRINT_CONFLICT.value,
                "Содержимое карточки изменилось после согласования (fingerprint не совпадает).",
                "approved_fingerprint",
            )
        )

    if not SKU_RE.match(draft.sku):
        issues.append(_issue("SKU_INVALID", "SKU: до 50 символов, A-Z, a-z, 0-9, '-' и '_'.", "sku"))
    title = draft.title.strip()
    if not title:
        issues.append(_issue("TITLE_MISSING", "Не задан заголовок.", "title"))
    elif len(title) > MAX_TITLE_LENGTH:
        issues.append(_issue("TITLE_TOO_LONG", f"Заголовок длиннее {MAX_TITLE_LENGTH} символов.", "title"))
    if not draft.description.strip():
        issues.append(_issue("DESCRIPTION_MISSING", "Не задано описание.", "description"))
    if not draft.category_id:
        issues.append(_issue("CATEGORY_MISSING", "Не выбрана категория eBay (leaf category).", "category_id"))
    if not draft.condition:
        issues.append(_issue("CONDITION_MISSING", "Не задано состояние товара (condition).", "condition"))
    if draft.epid and not draft.epid_confirmed:
        issues.append(
            _issue("EPID_NOT_CONFIRMED", "ePID можно использовать только после подтверждения пользователем.", "epid")
        )

    if draft.is_variation:
        issues.extend(_check_variations(draft))
    else:
        if draft.quantity < 1:
            issues.append(_issue("QUANTITY_INVALID", "Количество должно быть >= 1.", "quantity"))
        issues.extend(_check_price(draft.price, draft.price_confirmed, draft.currency, "price", draft.marketplace_id))

    issues.extend(
        validate_manifest(
            build_manifest(draft.image_urls), now=context.now, min_remaining_seconds=context.min_media_remaining_seconds
        )
    )
    issues.extend(_check_policies(draft, context))
    if context.required_aspects is not None:
        issues.extend(_check_aspects(draft, context.required_aspects))
    elif context.has_remote_data:
        issues.append(_issue("ASPECTS_NOT_CHECKED", "Обязательные aspects категории не загружены.", None, warning=True))

    return ReadinessReport.from_issues(issues, fingerprint=fingerprint, checked_remote=context.has_remote_data)
