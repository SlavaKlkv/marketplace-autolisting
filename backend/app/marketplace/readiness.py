"""Общие чистые проверки готовности `ListingDraft` к публикации на площадку."""

from __future__ import annotations

from decimal import Decimal
import re
from typing import Any

from app.marketplace.base import (
    IssueSeverity,
    ListingDraft,
    MarketplaceErrorCode,
    ReadinessIssue,
    ReadinessReport,
    compute_fingerprint,
)

SKU_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
MAX_TITLE_LENGTH = 200


def _issue(
    code: str,
    message: str,
    field_name: str | None = None,
    *,
    warning: bool = False,
    params: dict[str, Any] | None = None,
) -> ReadinessIssue:
    return ReadinessIssue(
        code=code,
        message=message,
        field=field_name,
        severity=IssueSeverity.WARNING if warning else IssueSeverity.BLOCKING,
        params=params or {},
    )


def _check_price(
    price: Decimal | None,
    confirmed: bool,
    currency: str,
    store_currency: str | None,
    *,
    adapter_key: str = "woocommerce",
) -> list[ReadinessIssue]:
    issues: list[ReadinessIssue] = []
    if price is None:
        return [_issue("PRICE_MISSING", "Не задана цена продажи.", "price")]
    if not confirmed:
        issues.append(_issue("PRICE_NOT_CONFIRMED", "Цена продажи должна быть подтверждена.", "price"))
    if not price.is_finite() or price <= 0 or int(price.as_tuple().exponent) < -2:
        issues.append(
            _issue("PRICE_INVALID", "Цена должна быть положительной, не более 2 знаков после запятой.", "price")
        )
    if not re.fullmatch(r"[A-Z]{3}", currency):
        issues.append(_issue("CURRENCY_INVALID", "Код валюты должен быть ISO 4217 (например, RUB).", "currency"))
    else:
        from app.services.currency_catalog import get_currency_catalog

        catalog = get_currency_catalog()
        if not catalog.marketplace_supported(adapter_key, currency):
            issues.append(
                _issue(
                    "CURRENCY_UNSUPPORTED",
                    f"Валюта {currency} не поддерживается для площадки {adapter_key}.",
                    "currency",
                    params={"currency": currency, "adapter": adapter_key},
                )
            )
        elif store_currency and currency != store_currency.upper():
            issues.append(
                _issue(
                    "CURRENCY_MISMATCH",
                    f"Валюта карточки {currency} не совпадает с валютой магазина {store_currency.upper()}.",
                    "currency",
                    params={"currency": currency, "store_currency": store_currency.upper()},
                )
            )
    return issues


def check_readiness(
    draft: ListingDraft,
    *,
    current_card_version: int | None = None,
    store_currency: str | None = None,
    adapter_key: str = "woocommerce",
    extra_issues: list[ReadinessIssue] | None = None,
) -> ReadinessReport:
    """Проверяет черновик: версия/fingerprint, SKU, заголовок, цена, остаток и фото."""
    issues: list[ReadinessIssue] = list(extra_issues or [])
    fingerprint = compute_fingerprint(draft)

    if current_card_version is not None and draft.card_version != current_card_version:
        issues.append(
            _issue(
                MarketplaceErrorCode.VERSION_CONFLICT.value,
                f"Версия карточки устарела: в черновике {draft.card_version}, актуальная {current_card_version}.",
                "card_version",
                params={"draft": draft.card_version, "actual": current_card_version},
            )
        )
    if not draft.approved_fingerprint:
        issues.append(_issue("FINGERPRINT_MISSING", "Карточка ещё не одобрена.", "approved_fingerprint"))
    elif draft.approved_fingerprint != fingerprint:
        issues.append(
            _issue(
                MarketplaceErrorCode.FINGERPRINT_CONFLICT.value,
                "Карточка изменилась после одобрения.",
                "approved_fingerprint",
            )
        )

    if not SKU_RE.match(draft.sku):
        issues.append(_issue("SKU_INVALID", "SKU: до 64 символов (A-Z, a-z, 0-9, '-' и '_').", "sku"))

    title = draft.title.strip()
    if not title:
        issues.append(_issue("TITLE_MISSING", "Не задан заголовок.", "title"))
    elif len(title) > MAX_TITLE_LENGTH:
        issues.append(
            _issue(
                "TITLE_TOO_LONG",
                f"Заголовок длиннее {MAX_TITLE_LENGTH} символов.",
                "title",
                params={"limit": MAX_TITLE_LENGTH},
            )
        )

    if not draft.description.strip():
        issues.append(_issue("DESCRIPTION_MISSING", "Описание не задано.", "description", warning=True))

    if draft.quantity < 0:
        issues.append(_issue("QUANTITY_INVALID", "Количество не может быть отрицательным.", "quantity"))

    issues.extend(
        _check_price(
            draft.price,
            draft.price_confirmed,
            draft.currency,
            store_currency,
            adapter_key=adapter_key,
        )
    )

    if not draft.image_urls:
        issues.append(
            _issue(
                "IMAGES_MISSING",
                "Нет фотографий товара (товар будет опубликован без фото).",
                "image_urls",
                warning=True,
            )
        )

    return ReadinessReport.from_issues(issues, fingerprint=fingerprint, checked_remote=False)
