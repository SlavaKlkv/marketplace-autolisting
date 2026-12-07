"""eBay Listing Readiness: чистые проверки без сети."""

from __future__ import annotations

from decimal import Decimal

from app.marketplace.base import ListingPolicies, ListingVariant, compute_fingerprint
from app.marketplace.ebay.readiness import AspectSpec, ReadinessContext, check_readiness
from tests.unit.stage7.conftest import NOW, approved, make_draft, make_variation_draft


def codes(report) -> set[str]:  # type: ignore[no-untyped-def]
    return {issue.code for issue in report.issues}


def ctx(**kwargs) -> ReadinessContext:  # type: ignore[no-untyped-def]
    return ReadinessContext(now=NOW, **kwargs)


def full_ctx() -> ReadinessContext:
    return ctx(
        required_aspects=[AspectSpec("Brand", required=True)],
        fulfillment_policy_ids={"F1"},
        payment_policy_ids={"P1"},
        return_policy_ids={"R1"},
        location_keys={"LOC1"},
    )


def test_valid_draft_is_ready() -> None:
    report = check_readiness(make_draft(), full_ctx())
    assert report.ready is True
    assert report.blocking == []
    assert report.checked_remote is True
    assert report.computed_fingerprint == compute_fingerprint(make_draft())


def test_local_only_report_is_not_remote() -> None:
    report = check_readiness(make_draft())
    assert report.checked_remote is False and report.ready is True


def test_fingerprint_is_stable_for_decimal_representation_and_ignores_version() -> None:
    a = make_draft(price=Decimal("10.0"))
    b = make_draft(price=Decimal("10.00"))
    assert a.approved_fingerprint == b.approved_fingerprint
    assert compute_fingerprint(a.model_copy(update={"card_version": 9})) == a.approved_fingerprint
    assert compute_fingerprint(make_draft(title="other")) != a.approved_fingerprint


def test_price_rules() -> None:
    assert "PRICE_MISSING" in codes(check_readiness(make_draft(price=None)))
    assert "PRICE_NOT_CONFIRMED" in codes(check_readiness(make_draft(price_confirmed=False)))
    assert "PRICE_INVALID" in codes(check_readiness(make_draft(price=Decimal("0"))))
    assert "PRICE_INVALID" in codes(check_readiness(make_draft(price=Decimal("1.999"))))
    assert "CURRENCY_INVALID" in codes(check_readiness(make_draft(currency="usd")))
    assert "CURRENCY_MISMATCH" in codes(check_readiness(make_draft(currency="EUR")))
    # неизвестный marketplace без таблицы валют не даёт CURRENCY_MISMATCH
    assert "CURRENCY_MISMATCH" not in codes(check_readiness(make_draft(marketplace_id="EBAY_CA", currency="CAD")))


def test_version_and_fingerprint_conflicts() -> None:
    draft = make_draft()
    assert "VERSION_CONFLICT" in codes(check_readiness(draft, current_card_version=2))
    assert "VERSION_CONFLICT" not in codes(check_readiness(draft, current_card_version=1))
    assert "FINGERPRINT_MISSING" in codes(check_readiness(draft.model_copy(update={"approved_fingerprint": None})))
    changed = draft.model_copy(update={"description": "изменено"})
    assert "FINGERPRINT_CONFLICT" in codes(check_readiness(changed))


def test_required_structural_fields() -> None:
    draft = approved(
        make_draft(
            sku="bad sku!", title="  ", description="", category_id=None, condition=None, quantity=0, image_urls=[]
        )
    )
    found = codes(check_readiness(draft))
    assert {
        "SKU_INVALID",
        "TITLE_MISSING",
        "DESCRIPTION_MISSING",
        "CATEGORY_MISSING",
        "CONDITION_MISSING",
        "QUANTITY_INVALID",
        "IMAGES_MISSING",
    } <= found
    assert "TITLE_TOO_LONG" in codes(check_readiness(make_draft(title="x" * 81)))


def test_epid_requires_user_confirmation() -> None:
    assert "EPID_NOT_CONFIRMED" in codes(check_readiness(make_draft(epid="123")))
    assert "EPID_NOT_CONFIRMED" not in codes(check_readiness(make_draft(epid="123", epid_confirmed=True)))


def test_policies_and_location() -> None:
    draft = make_draft(policies=ListingPolicies(), merchant_location_key=None)
    found = codes(check_readiness(draft))
    assert {"POLICY_MISSING", "LOCATION_MISSING"} <= found

    wrong = make_draft(
        policies=ListingPolicies(fulfillment_policy_id="X", payment_policy_id="Y", return_policy_id="Z"),
        merchant_location_key="NOPE",
    )
    found = codes(check_readiness(wrong, full_ctx()))
    assert {"POLICY_NOT_FOUND", "LOCATION_NOT_FOUND"} <= found


def test_required_aspects_modes_and_cardinality() -> None:
    specs = [
        AspectSpec("Brand", required=True),
        AspectSpec("Material", required=True),
        AspectSpec("Color", mode="SELECTION_ONLY", allowed_values=("Red", "Blue")),
    ]
    draft = make_draft(aspects={"Brand": ["A", "B"], "Color": ["Green"]})
    found = codes(check_readiness(draft, ctx(required_aspects=specs)))
    assert {"ASPECT_MISSING", "ASPECT_CARDINALITY", "ASPECT_VALUE_INVALID"} <= found
    ok = make_draft(aspects={"Brand": ["A"], "Material": ["Steel"], "Color": ["red"]})
    assert check_readiness(ok, ctx(required_aspects=specs)).ready is True


def test_aspects_not_loaded_warning_when_remote_partially_available() -> None:
    report = check_readiness(
        make_draft(), ctx(fulfillment_policy_ids={"F1"}, payment_policy_ids={"P1"}, return_policy_ids={"R1"})
    )
    assert "ASPECTS_NOT_CHECKED" in codes(report)
    assert report.ready is True  # это предупреждение, не блокировка


def test_media_checks_in_readiness() -> None:
    dup = make_draft(image_urls=["https://cdn.example.com/a.jpg", "https://cdn.example.com/a.jpg"])
    assert "MEDIA_DUPLICATE" in codes(check_readiness(dup, ctx()))
    many = make_draft(image_urls=[f"https://cdn.example.com/{i}.jpg" for i in range(25)])
    assert "MEDIA_TOO_MANY" in codes(check_readiness(many, ctx()))
    http = make_draft(image_urls=["http://cdn.example.com/a.jpg"])
    assert "MEDIA_URL_INVALID" in codes(check_readiness(http, ctx()))


def test_variation_valid() -> None:
    specs = [AspectSpec("Brand", required=True), AspectSpec("Color", required=True, enabled_for_variations=True)]
    report = check_readiness(make_variation_draft(), ctx(required_aspects=specs))
    assert report.ready is True, report.issues


def test_variation_structure_errors() -> None:
    draft = make_variation_draft(
        variants=[
            ListingVariant(sku="A", aspects={"Color": ["Red"]}, price=Decimal("5"), price_confirmed=True, quantity=1),
            ListingVariant(sku="A", aspects={"Color": ["Red"]}, price=None, quantity=0),
            ListingVariant(sku="bad sku", aspects={}, price=Decimal("5"), price_confirmed=False, quantity=1),
        ],
        aspects_image_varies_by=["Size"],
    )
    found = codes(check_readiness(draft, ctx()))
    assert {
        "SKU_DUPLICATE",
        "SKU_INVALID",
        "QUANTITY_INVALID",
        "PRICE_MISSING",
        "PRICE_NOT_CONFIRMED",
        "VARIANT_ASPECT_MISSING",
        "VARIANT_COMBINATION_DUPLICATE",
        "IMAGE_VARIES_BY_INVALID",
    } <= found


def test_variation_too_few_and_missing_varies_by_and_group_key_conflict() -> None:
    draft = make_variation_draft(
        sku="SKU-RED",
        variants=[
            ListingVariant(
                sku="SKU-RED", aspects={"Color": ["Red"]}, price=Decimal("5"), price_confirmed=True, quantity=1
            )
        ],
        varies_by=[],
        aspects_image_varies_by=[],
    )
    found = codes(check_readiness(draft, ctx()))
    assert {"VARIANTS_TOO_FEW", "VARIES_BY_MISSING", "SKU_CONFLICT"} <= found


def test_variant_inherits_confirmed_group_price() -> None:
    variants = [
        ListingVariant(sku="V1", aspects={"Color": ["Red"]}, quantity=1),
        ListingVariant(sku="V2", aspects={"Color": ["Blue"]}, quantity=1),
    ]
    inherited = make_variation_draft(variants=variants, price=Decimal("9.99"), price_confirmed=True)
    assert check_readiness(inherited, ctx()).ready is True


def test_variation_aspect_not_enabled_for_variations_and_required_per_variant() -> None:
    specs = [AspectSpec("Color", required=True, enabled_for_variations=False)]
    draft = make_variation_draft()
    found = codes(check_readiness(draft, ctx(required_aspects=specs)))
    assert "ASPECT_NOT_FOR_VARIATIONS" in found
    broken = make_variation_draft(
        variants=[
            ListingVariant(sku="V1", aspects={"Color": ["Red"]}, price=Decimal("5"), price_confirmed=True, quantity=1),
            ListingVariant(sku="V2", aspects={"Color": ["Blue"]}, price=Decimal("5"), price_confirmed=True, quantity=1),
        ]
    )
    specs2 = [AspectSpec("Size", required=True)]
    assert "ASPECT_MISSING" in codes(check_readiness(broken, ctx(required_aspects=specs2)))
