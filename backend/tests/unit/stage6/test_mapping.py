"""Тесты MarketplaceListingMapping: валидация, fingerprint, версионность и воспроизводимость payload."""

import json
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from sqlalchemy.orm import Session

from app.export.mapping import (
    UNCLASSIFIED,
    MappingValidationError,
    apply_mapping,
    find_mapping_file,
    load_mapping,
    parse_mapping,
    resolve_group,
    upsert_mapping,
)
from app.models import MarketplaceListingMapping
from tests.unit.stage6.conftest import DEFAULT_MAPPING_PATH, make_card


def _raw(**overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "code": "test_map",
        "version": "1",
        "adapter_key": "woocommerce",
        "marketplace_id": "WOOCOMMERCE",
        "fields": [
            {
                "target": "title",
                "source": "locales.{locale}.title",
                "required": True,
                "transform": "strip",
                "max_length": 5,
            },
            {"target": "price", "source": "payload.price.amount", "transform": "decimal2"},
            {"target": "qty", "default": "3", "transform": "int"},
        ],
    }
    base.update(overrides)
    return base


def test_default_mapping_loads_and_fingerprint_is_stable() -> None:
    """Файл из configs/ валидируется, fingerprint — SHA-256 и не меняется между загрузками."""
    first = load_mapping(DEFAULT_MAPPING_PATH)
    second = load_mapping(DEFAULT_MAPPING_PATH)
    assert first.code == "default_woocommerce"
    assert first.version == "1"
    assert len(first.fingerprint) == 64
    assert first.fingerprint == second.fingerprint


def test_fingerprint_changes_with_rules_but_not_with_key_order() -> None:
    """Любая правка правил меняет fingerprint; порядок ключей в исходнике не влияет."""
    base = parse_mapping(_raw())
    reordered = parse_mapping(dict(reversed(list(_raw().items()))))
    changed = parse_mapping(_raw(currency_code="EUR"))
    assert base.fingerprint == reordered.fingerprint
    assert base.fingerprint != changed.fingerprint


def test_declared_fingerprint_must_match() -> None:
    """Заявленный fingerprint сверяется с вычисленным."""
    good = parse_mapping(_raw())
    assert parse_mapping(_raw(fingerprint=good.fingerprint)).fingerprint == good.fingerprint
    with pytest.raises(MappingValidationError, match="fingerprint"):
        parse_mapping(_raw(fingerprint="0" * 64))


@pytest.mark.parametrize(
    "overrides",
    [
        {"code": "Bad Code!"},
        {"fields": []},
        {"fields": [{"target": "a", "source": "x"}, {"target": "a", "source": "y"}]},
        {"fields": [{"target": "a"}]},
        {"currency_code": "12$"},
        {"unknown": 1},
    ],
)
def test_invalid_mapping_rejected(overrides: dict[str, Any]) -> None:
    """Схема отвергает небезопасный код, пустые/дублирующиеся правила и лишние поля."""
    with pytest.raises(MappingValidationError):
        parse_mapping(_raw(**overrides))


def test_load_mapping_json_and_errors(tmp_path: Path) -> None:
    """JSON поддерживается; битые и нечитаемые файлы дают MappingValidationError."""
    good = tmp_path / "m.json"
    good.write_text(json.dumps(_raw()), encoding="utf-8")
    assert load_mapping(good).code == "test_map"

    broken = tmp_path / "broken.yaml"
    broken.write_text("a: [unclosed", encoding="utf-8")
    with pytest.raises(MappingValidationError, match="YAML/JSON"):
        load_mapping(broken)

    scalar = tmp_path / "scalar.yaml"
    scalar.write_text("- 1\n- 2\n", encoding="utf-8")
    with pytest.raises(MappingValidationError, match="объектом"):
        load_mapping(scalar)

    with pytest.raises(MappingValidationError, match="прочитать"):
        load_mapping(tmp_path / "missing.yaml")


def test_find_mapping_file_blocks_path_traversal(tmp_path: Path) -> None:
    """Код mapping не может выйти за пределы каталога."""
    (tmp_path / "ok.yml").write_text("x: 1", encoding="utf-8")
    assert find_mapping_file("ok", [tmp_path]) == tmp_path / "ok.yml"
    assert find_mapping_file("../ok", [tmp_path]) is None
    assert find_mapping_file("absent", [tmp_path]) is None


def test_apply_mapping_is_reproducible_and_order_independent() -> None:
    """Один набор карточек в любом порядке даёт идентичный payload."""
    mapping = load_mapping(DEFAULT_MAPPING_PATH)
    cards = [make_card(category=c, title=f"Item {i}") for i, c in enumerate(["b", "a", None, "a"])]
    first = apply_mapping(mapping, cards)
    second = apply_mapping(mapping, list(reversed(cards)))
    assert json.dumps(first, sort_keys=True) == json.dumps(second, sort_keys=True)
    groups = [item["group"] for item in first["items"]]
    assert groups == ["a", "a", "b", UNCLASSIFIED]


def test_apply_mapping_transforms_and_issues() -> None:
    """Трансформации, усечение, обязательные и некорректные значения отражаются в issues."""
    mapping = parse_mapping(_raw())
    ok = apply_mapping(mapping, [make_card(title="  Hello world  ")])["items"][0]
    assert ok["listing"] == {"title": "Hello", "price": "20.00", "qty": 3}
    assert [i["code"] for i in ok["issues"]] == ["VALUE_TRUNCATED"]
    assert ok["ready"] is True

    missing = apply_mapping(mapping, [make_card(title=None, price="abc")])["items"][0]
    codes = {(i["code"], i["field"]) for i in missing["issues"]}
    assert ("REQUIRED_FIELD_MISSING", "title") in codes
    assert ("INVALID_VALUE", "price") in codes
    assert missing["ready"] is False
    assert missing["listing"]["title"] is None


@pytest.mark.parametrize("price", ["NaN", "Infinity"])
def test_non_finite_price_is_invalid(price: str) -> None:
    """NaN и Infinity не допускаются в числовых полях."""
    item = apply_mapping(parse_mapping(_raw()), [make_card(price=price)])["items"][0]
    assert any(i["code"] == "INVALID_VALUE" for i in item["issues"])


def test_other_transforms_and_int_error() -> None:
    """upper/lower/str и ошибка int-преобразования."""
    mapping = parse_mapping(
        _raw(
            fields=[
                {"target": "u", "source": "payload.brand_name", "transform": "upper"},
                {"target": "l", "source": "payload.brand_name", "transform": "lower"},
                {"target": "s", "source": "payload.n", "transform": "str"},
                {"target": "n", "source": "payload.bad", "transform": "int"},
                {"target": "raw", "source": "payload.price", "transform": "none"},
            ]
        )
    )
    card = make_card(extra_payload={"n": 5, "bad": "x1"})
    item = apply_mapping(mapping, [card])["items"][0]
    assert item["listing"]["u"] == " ACME "
    assert item["listing"]["l"] == " acme "
    assert item["listing"]["s"] == "5"
    assert item["listing"]["n"] is None
    assert item["listing"]["raw"] == {"amount": "19.999"}
    assert item["issues"][0]["code"] == "INVALID_VALUE"


def test_locale_fallback_and_override() -> None:
    """Локаль берётся из запроса, затем из mapping, затем из fallback."""
    mapping = parse_mapping(
        _raw(
            locale="de", fallback_locales=["ru", "en"], fields=[{"target": "title", "source": "locales.{locale}.title"}]
        )
    )
    card = make_card(title="English only")
    payload = apply_mapping(mapping, [card])
    assert payload["locale"] == "de"
    assert payload["items"][0]["listing"]["title"] == "English only"
    assert apply_mapping(mapping, [card], locale="en")["locale"] == "en"


def test_resolve_group_and_category_map() -> None:
    """С category_map неизвестные коды уходят в UNCLASSIFIED и получают внешнюю категорию по умолчанию."""
    mapping = parse_mapping(_raw(category_map={"tools": "631"}, external_category_id="999"))
    assert resolve_group(mapping, "tools") == "tools"
    assert resolve_group(mapping, "toys") == UNCLASSIFIED
    assert resolve_group(mapping, "  ") == UNCLASSIFIED
    items = apply_mapping(mapping, [make_card(category="tools"), make_card(category="toys")])["items"]
    by_group = {i["group"]: i["external_category_id"] for i in items}
    assert by_group == {"tools": "631", UNCLASSIFIED: "999"}


def test_currency_override_uppercased() -> None:
    """Валюта запроса приводится к верхнему регистру."""
    payload = apply_mapping(parse_mapping(_raw()), [make_card()], currency_code="eur")
    assert payload["currency_code"] == "EUR"


def test_upsert_mapping_idempotent_and_immutable_version(session: Session) -> None:
    """Версия mapping сохраняется один раз; изменённое содержимое той же версии запрещено."""
    mapping = parse_mapping(_raw())
    first = upsert_mapping(session, mapping)
    again = upsert_mapping(session, mapping)
    session.commit()
    assert first.id == again.id
    assert session.query(MarketplaceListingMapping).count() == 1
    assert isinstance(first.id, UUID)
    assert first.fingerprint == mapping.fingerprint

    with pytest.raises(MappingValidationError, match="повысьте version"):
        upsert_mapping(session, parse_mapping(_raw(currency_code="EUR")))

    bumped = upsert_mapping(session, parse_mapping(_raw(version="2", currency_code="EUR")))
    assert bumped.id != first.id
