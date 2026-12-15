"""Подписи/текст чата → подсказки полей карточки и уточнения роли."""

from __future__ import annotations

from app.channels.chat_field_hints import (
    CaptionDisposition,
    hints_for_field_role,
    plan_caption_text,
)
from app.channels.chat_intent import TextIntent, classify_text
from app.providers.vlm.parsing import _build_extraction_prompt, _strip_scene_caption_noise


def test_bare_number_needs_field_role() -> None:
    plan = plan_caption_text("23000")
    assert plan.disposition == CaptionDisposition.CLARIFY_FIELD_ROLE
    assert plan.ambiguous_token == "23000"
    assert classify_text("23000") == TextIntent.FIELD_ROLE


def test_labeled_price_applies_as_hint() -> None:
    plan = plan_caption_text("цена 23000")
    assert plan.disposition == CaptionDisposition.APPLY_HINTS
    assert plan.hints.price_amount == "23000"
    assert plan.hints.currency == "RUB"


def test_currency_price_applies_as_hint() -> None:
    plan = plan_caption_text("23000 ₽")
    assert plan.disposition == CaptionDisposition.APPLY_HINTS
    assert plan.hints.price_amount == "23000"
    assert plan.hints.currency == "RUB"


def test_sku_label_applies_as_hint() -> None:
    plan = plan_caption_text("артикул HD-590")
    assert plan.disposition == CaptionDisposition.APPLY_HINTS
    assert plan.hints.sku == "HD-590"


def test_field_role_resolution() -> None:
    price = hints_for_field_role(role="price", token="23000", default_currency="RUB")
    assert price is not None
    assert price.price_amount == "23000"
    assert price.currency == "RUB"
    sku = hints_for_field_role(role="sku", token="23000")
    assert sku is not None
    assert sku.sku == "23000"
    assert hints_for_field_role(role="skip", token="23000") is None


def test_product_listing_path_unchanged_for_rich_text() -> None:
    text = "SKU: ABC-1\nPrice: USD 12\nНазвание: Стол дубовый\nОписание: для офиса"
    assert classify_text(text) == TextIntent.PRODUCT_LISTING
    assert classify_text("Продаём партию светильников") == TextIntent.AMBIGUOUS


def test_strip_scene_caption_noise() -> None:
    raw = (
        "Беспроводные наушники Beats черного цвета. "
        "Товар представлен на белом фоне. "
        "На амбушюрах логотип в виде буквы «b»."
    )
    cleaned = _strip_scene_caption_noise(raw)
    assert "белом фоне" not in cleaned.lower()
    assert "буквы" not in cleaned.lower()
    assert "Beats" in cleaned or "наушники" in cleaned.lower()


def test_standalone_photo_prompt_forbids_scene_caption() -> None:
    prompt = _build_extraction_prompt("photo.jpg", None)
    assert "marketplace product copy" in prompt
    assert "white backdrop" in prompt
    assert "letter b" in prompt


def test_short_caption_becomes_description_hint() -> None:
    plan = plan_caption_text("Наушники Beats Studio")
    assert plan.disposition == CaptionDisposition.APPLY_HINTS
    assert plan.hints.description == "Наушники Beats Studio"


def test_ignore_tiny_noise_caption() -> None:
    plan = plan_caption_text("ок")
    assert plan.disposition == CaptionDisposition.IGNORE


def test_product_listing_disposition_for_rich_caption() -> None:
    text = (
        "Продаём партию светильников настольных.\n"
        "Материал металл, цвет чёрный.\n"
        "Габариты 20x20x40, бренд LocalBrand, наличие по запросу."
    )
    plan = plan_caption_text(text)
    assert plan.disposition in {
        CaptionDisposition.PRODUCT_LISTING,
        CaptionDisposition.CLARIFY_PRODUCT_LISTING,
    }


def test_hints_snapshot_roundtrip_and_merge() -> None:
    from app.channels.chat_field_hints import ChatFieldHints, hints_from_snapshot, merge_hint_snapshots

    hints = ChatFieldHints(price_amount="100", currency="USD", sku="A-1")
    snap = hints.to_snapshot()
    restored = hints_from_snapshot(snap)
    assert restored is not None
    assert restored.price_amount == "100"
    assert restored.sku == "A-1"
    merged = merge_hint_snapshots({"price_amount": "1"}, {"sku": "Z"}, None)
    assert merged == {"price_amount": "1", "sku": "Z"}
    assert hints_from_snapshot({}) is None
    assert hints_from_snapshot("bad") is None
