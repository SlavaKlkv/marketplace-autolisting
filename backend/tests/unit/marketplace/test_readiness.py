"""Тесты чистой проверки готовности (`app.marketplace.readiness`)."""

from __future__ import annotations

from decimal import Decimal

from app.marketplace.base import IssueSeverity, compute_fingerprint
from app.marketplace.readiness import check_readiness
from tests.unit.marketplace.conftest import make_draft


def test_valid_draft_is_ready() -> None:
    draft = make_draft()
    report = check_readiness(draft, current_card_version=1, store_currency="RUB")
    assert report.ready is True
    assert report.blocking == []
    assert report.computed_fingerprint == compute_fingerprint(draft)


def test_version_and_fingerprint_conflicts() -> None:
    draft = make_draft()
    stale_ver = check_readiness(draft, current_card_version=2, store_currency="RUB")
    assert "VERSION_CONFLICT" in {i.code for i in stale_ver.blocking}

    tampered = draft.model_copy(update={"title": "Другой заголовок"})
    stale_fp = check_readiness(tampered, current_card_version=1, store_currency="RUB")
    assert "FINGERPRINT_CONFLICT" in {i.code for i in stale_fp.blocking}

    missing_fp = draft.model_copy(update={"approved_fingerprint": None})
    assert "FINGERPRINT_MISSING" in {i.code for i in check_readiness(missing_fp).blocking}


def test_sku_title_price_currency_and_quantity_rules() -> None:
    bad = make_draft(
        sku="плохой sku!",
        title="",
        price=Decimal("-1"),
        price_confirmed=False,
        currency="USD",
        quantity=-1,
    )
    report = check_readiness(bad, store_currency="RUB")
    codes = {issue.code for issue in report.blocking}
    assert {
        "SKU_INVALID",
        "TITLE_MISSING",
        "PRICE_INVALID",
        "PRICE_NOT_CONFIRMED",
        "CURRENCY_MISMATCH",
        "QUANTITY_INVALID",
    } <= codes


def test_missing_images_and_description_are_warnings_only() -> None:
    draft = make_draft(description="", image_urls=[])
    report = check_readiness(draft, store_currency="RUB")
    assert report.ready is True
    warning_codes = {i.code for i in report.issues if i.severity == IssueSeverity.WARNING}
    assert warning_codes == {"DESCRIPTION_MISSING", "IMAGES_MISSING"}
