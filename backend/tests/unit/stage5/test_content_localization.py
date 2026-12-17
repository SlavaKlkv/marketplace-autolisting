"""ContentProfile, локализация ru/en/zh-CN с оригиналом и «Оригинал», readiness."""

from __future__ import annotations

from decimal import Decimal
import json
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest
from sqlalchemy.orm import Session
import yaml

from app.agents.card_content import CardContentAgent
from app.agents.contracts import CardContentInput
from app.models import ContentProfile
from app.providers.fx import SnapshotExchangeRates
from app.services.content_profile import (
    ContentProfileConfig,
    default_content_profile,
    fingerprint_config,
    load_content_profile_file,
    resolve_content_profile,
    upsert_content_profile,
)
from app.services.localization import (
    ORIGINAL_LABELS,
    ProviderTextTranslator,
    build_locales,
    detect_language,
    price_display,
    required_fx_pairs,
)
from app.services.readiness import compute_readiness
from tests.unit.stage5.conftest import FACTS, PROFILE_PATH, load_profile


def test_load_default_profile_file() -> None:
    profile = load_content_profile_file(PROFILE_PATH)
    assert (profile.code, profile.version, profile.status) == ("default", "1.0.0", "ACTIVE")
    assert profile.config.locales == ["ru", "en", "zh-CN"]
    assert profile.config.limits.title_max_length == 120
    assert profile.fingerprint == fingerprint_config(profile.config)
    assert any(rule.code == "HOME.FURNITURE" for rule in profile.config.categories)


def test_profile_rejects_unknown_keys_and_non_objects(tmp_path: Path) -> None:
    bad = tmp_path / "bad.yaml"
    bad.write_text(yaml.safe_dump({"code": "x", "config": {"toon": "x"}}), encoding="utf-8")
    with pytest.raises(ValueError):
        load_content_profile_file(bad)
    listing = tmp_path / "list.json"
    listing.write_text("[]", encoding="utf-8")
    with pytest.raises(ValueError):
        load_content_profile_file(listing)


def test_profile_fingerprint_is_stable_and_json_supported(tmp_path: Path) -> None:
    config = {"tone": "formal", "locales": ["ru"]}
    path = tmp_path / "formal.json"
    path.write_text(json.dumps({"config": config}), encoding="utf-8")
    first = load_content_profile_file(path)
    path.write_text(json.dumps({"config": dict(reversed(list(config.items()))), "version": 2}), encoding="utf-8")
    second = load_content_profile_file(path)
    assert (first.code, first.version) == ("formal", "1") and second.version == "2"
    assert first.fingerprint == second.fingerprint
    assert fingerprint_config(ContentProfileConfig(tone="other")) != first.fingerprint


def test_upsert_content_profile(session: Session, tmp_path: Path) -> None:
    path = tmp_path / "a.yaml"
    path.write_text(yaml.safe_dump({"code": "a", "version": "1", "config": {}}), encoding="utf-8")
    contract = load_content_profile_file(path)
    created = upsert_content_profile(session, contract)
    assert created.code == "a"
    contract.config.tone = "changed"
    updated = upsert_content_profile(session, contract)
    assert updated.id == created.id and updated.config["tone"] == "changed"
    assert session.query(ContentProfile).count() == 1


def test_resolve_profile_falls_back_to_builtin(tmp_path: Path) -> None:
    assert resolve_content_profile(PROFILE_PATH.parent).version == "1.0.0"
    assert resolve_content_profile(tmp_path / "missing").version == "builtin"
    (tmp_path / "other.yaml").write_text(yaml.safe_dump({"code": "other"}), encoding="utf-8")
    (tmp_path / "skip.txt").write_text("x", encoding="utf-8")
    assert resolve_content_profile(tmp_path, "default").version == "builtin"
    assert resolve_content_profile(tmp_path, "other").code == "other"
    assert default_content_profile().config.field_dependencies["title"]


def _payload(facts: dict[str, Any] | None = None) -> dict[str, Any]:
    agent = CardContentAgent(load_profile())
    return agent.run(
        CardContentInput(processing_job_id=uuid4(), product_id=uuid4(), confirmed_facts=facts or FACTS)
    ).card.payload


def test_locales_keep_verbatim_original_with_marker() -> None:
    locales = {item["locale"]: item for item in build_locales(_payload(), profile=load_profile())}
    assert set(locales) == {"ru", "en", "zh-CN"}
    ru, en = locales["ru"], locales["en"]
    assert ru["is_original"] and ru["fields"]["original_marker"] == "Оригинал"
    assert ru["title"] == FACTS["title"] and ru["description"] == FACTS["description"]
    assert ru["fields"]["translation_status"] == "ORIGINAL"
    assert not en["is_original"] and en["fields"]["original_marker"] is None
    # Дословный оригинал сохраняется во всех локалях
    for item in locales.values():
        assert item["original_title"] == FACTS["title"]
        assert item["original_description"] == FACTS["description"]
        assert item["original_language"] == "ru"
    assert en["fields"]["translation_status"] == "TEMPLATE"
    assert en["fields"]["bullets"][0] == "Color: чёрный"
    assert locales["zh-CN"]["fields"]["origin_label"] == ORIGINAL_LABELS["zh-CN"]


def test_english_source_marks_en_as_original() -> None:
    facts = {"title": "Office chair Comfort", "price": "10", "currency": "USD"}
    locales = {item["locale"]: item for item in build_locales(_payload(facts), profile=load_profile())}
    assert locales["en"]["is_original"] and locales["en"]["original_language"] == "en"
    assert locales["ru"]["fields"]["original_marker"] is None


def test_english_title_is_translated_with_russian_description() -> None:
    payload = _payload({"title": "Bathroom vanity cabinet", "description": "Тумба из МДФ серого цвета"})
    translator = ProviderTextTranslator(
        _Provider(lambda p: "Тумба для ванной комнаты" if p["target_language"] == "ru" else p["text"])
    )
    locales = {item["locale"]: item for item in build_locales(payload, profile=load_profile(), translator=translator)}

    assert locales["ru"]["title"] == "Тумба для ванной комнаты"
    assert locales["ru"]["description"] == "Тумба из МДФ серого цвета"
    assert locales["ru"]["original_title"] == "Bathroom vanity cabinet"
    assert locales["ru"]["fields"]["translation_status"] == "TRANSLATED"
    assert locales["en"]["title"] == "Bathroom vanity cabinet"


def test_untranslated_mixed_language_title_is_flagged() -> None:
    payload = _payload({"title": "Bathroom vanity cabinet", "description": "Тумба из МДФ серого цвета"})
    locales = {item["locale"]: item for item in build_locales(payload, profile=load_profile())}

    assert locales["ru"]["title"] == "Bathroom vanity cabinet"
    assert locales["ru"]["fields"]["translation_issues"] == ["title"]


def test_generated_russian_title_is_used_without_translator() -> None:
    payload = _payload({"title": "Bathroom vanity cabinet", "description": "Тумба из МДФ серого цвета"})
    payload["fields"]["title"] = "Тумба для ванной комнаты"
    locales = {item["locale"]: item for item in build_locales(payload, profile=load_profile())}

    assert locales["ru"]["title"] == "Тумба для ванной комнаты"
    assert locales["ru"]["fields"]["translation_status"] == "TRANSLATED"


def test_regenerated_ai_description_replaces_original_fact_in_source_locale() -> None:
    """Регенерация поля моделью обновляет исходную локаль, а не только payload."""
    payload = _payload()
    generated = "Кресло офисное с обивкой чёрного цвета для работы."
    payload["fields"]["description"] = generated
    payload["field_origins"]["description"] = "GENERATED"
    payload["generation"]["regenerated_fields"] = ["description"]
    payload["generation"]["fallback_fields"] = []

    locales = {item["locale"]: item for item in build_locales(payload, profile=load_profile())}

    assert locales["ru"]["description"] == generated
    assert locales["ru"]["fields"]["translation_status"] == "TRANSLATED"
    # Исходный факт сохраняется в `original_description` для маркера «Оригинал».
    assert locales["ru"]["original_description"] == FACTS["description"]


def test_deterministic_description_keeps_verbatim_original_in_source_locale() -> None:
    """Шаблонная сборка без модели не подменяет дословный оригинал в исходной локали."""
    payload = _payload()
    payload["fields"]["description"] = "Другой текст шаблона"
    payload["field_origins"]["description"] = "DETERMINISTIC"
    payload["generation"]["regenerated_fields"] = ["description"]

    locales = {item["locale"]: item for item in build_locales(payload, profile=load_profile())}

    assert locales["ru"]["description"] == FACTS["description"]


class _Provider:
    provider_name = "fake"

    def __init__(self, response: Any) -> None:
        self.response = response
        self.calls = 0

    def generate_structured(self, *, prompt: str, schema_name: str, payload: dict[str, Any]) -> dict[str, Any]:
        self.calls += 1
        assert schema_name in {"TranslationResult", "BatchTranslationResult"}
        if isinstance(self.response, Exception):
            raise self.response
        if schema_name == "BatchTranslationResult":
            target_language = payload["target_language"]
            translated_items: dict[str, Any] = {}
            for key, text in payload["items"].items():
                item_payload = {"text": text, "target_language": target_language}
                translated_items[key] = self.response(item_payload) if callable(self.response) else self.response
            return {"items": translated_items}
        return {"text": self.response(payload) if callable(self.response) else self.response}


def test_translation_is_used_only_when_numbers_preserved() -> None:
    payload = _payload()
    good = ProviderTextTranslator(_Provider(lambda p: f"[{p['target_language']}] {p['text']}"))
    locales = {i["locale"]: i for i in build_locales(payload, profile=load_profile(), translator=good)}
    assert locales["en"]["title"].startswith("[en] ")
    assert locales["en"]["fields"]["translation_status"] == "TRANSLATED"
    assert locales["en"]["original_title"] == FACTS["title"]  # оригинал не перезаписан
    invented = ProviderTextTranslator(_Provider("Chair for 10 years 999"))
    fallback = {i["locale"]: i for i in build_locales(payload, profile=load_profile(), translator=invented)}
    assert fallback["en"]["fields"]["translation_status"] == "TEMPLATE"
    for failing in (ProviderTextTranslator(_Provider(RuntimeError("down"))), ProviderTextTranslator(_Provider(None))):
        result = {i["locale"]: i for i in build_locales(payload, profile=load_profile(), translator=failing)}
        assert result["zh-CN"]["fields"]["translation_status"] == "TEMPLATE"


def test_detect_language() -> None:
    assert detect_language("办公椅") == "zh-CN"
    assert detect_language("Кресло") == "ru"
    assert detect_language("Chair") == "en"


def test_price_display_uses_snapshot_decimal() -> None:
    snapshot = SnapshotExchangeRates(uuid4(), {("RUB", "USD"): Decimal("0.011"), ("RUB", "CNY"): Decimal("0.08")})
    price = {"amount": "1200.50", "currency": "RUB"}
    en = price_display(price, "en", snapshot)
    assert en is not None and en["converted"]["amount"] == "13.21" and en["converted"]["currency"] == "USD"
    ru = price_display(price, "ru", snapshot)
    assert ru is not None and ru["converted"] is None  # та же валюта
    assert price_display(price, "en", None) == {"original": price, "converted": None}
    no_pair = SnapshotExchangeRates(uuid4(), {("EUR", "USD"): Decimal("1.1")})
    missing = price_display(price, "en", no_pair)
    assert missing is not None and missing["converted"] is None
    assert price_display(None, "en", snapshot) is None
    assert required_fx_pairs(None) == []
    assert required_fx_pairs("USD", ["ru", "en", "de"]) == [("USD", "RUB")]


def test_readiness_checks() -> None:
    profile = load_profile()
    payload = _payload()
    locales = [{"locale": loc, "title": "t"} for loc in profile.config.locales]
    base: dict[str, Any] = {
        "payload": payload,
        "category_code": "FURNITURE.OFFICE.CHAIRS",
        "locales": locales,
        "media_count": 2,
        "open_blocking_clarifications": 0,
        "approval_current": True,
        "profile": profile,
    }
    assert compute_readiness(**base).ready
    failing = compute_readiness(
        **{
            **base,
            "payload": {"fields": {}, "media": {"excluded": ["a", "b"]}},
            "category_code": "UNCATEGORIZED",
            "locales": [],
            "open_blocking_clarifications": 2,
            "approval_current": False,
        }
    )
    codes = {check.code for check in failing.checks if not check.ok}
    assert codes == {
        "field:title",
        "field:description",
        "field:price",
        "field:category",
        "locales",
        "media",
        "clarifications",
        "approval",
    }
    assert not failing.ready
    untranslated = compute_readiness(
        **{
            **base,
            "locales": [
                {**item, "fields": {"translation_issues": ["title"]}} if item["locale"] == "ru" else item
                for item in locales
            ],
        }
    )
    assert not untranslated.ready
    assert any("Не переведено название" in check.message for check in untranslated.checks if not check.ok)
    profile.config.readiness.required_fields = ["bullets"]
    assert compute_readiness(**{**base, "payload": {"fields": {"bullets": ["x"]}}, "profile": profile}).ready


def test_translator_prompt_includes_target_language_and_brand_rule() -> None:
    """Промпт переводчика требует целевой язык и сохранение брендов/артикулов."""
    captured: list[tuple[str, dict[str, Any]]] = []

    class _CapturingTranslatorProvider:
        provider_name = "capture"

        def generate_structured(self, *, prompt: str, schema_name: str, payload: dict[str, Any]) -> dict[str, Any]:
            assert schema_name == "TranslationResult"
            captured.append((prompt, payload))
            return {"text": "УЗО Schneider"}

    translator = ProviderTextTranslator(_CapturingTranslatorProvider())
    out = translator.translate(text="Schneider Leakage Circuit Breaker", source_language="en", target_language="ru")
    assert out == "УЗО Schneider"
    assert "русском языке (ru)" in captured[0][0]
    assert "брендов" in captured[0][0]
    assert '{"text": "<перевод>"}' in captured[0][0]


def test_build_locales_uses_generated_fields_for_generation_locale_without_retranslating() -> None:
    """Если карточка уже сгенерирована на ru (при источнике на en), ru локаль берёт fields без вызова translator."""
    calls: list[str] = []

    class _CountingProvider:
        provider_name = "counting"

        def generate_structured(self, *, prompt: str, schema_name: str, payload: dict[str, Any]) -> dict[str, Any]:
            del prompt, schema_name
            calls.append(str(payload["target_language"]))
            return {"text": f"[{payload['target_language']}] {payload['text']}"}

    payload = {
        "facts": {"title": "Leakage Circuit Breaker", "description": "White breaker with purple switch"},
        "fields": {
            "title": "УЗО (выключатель дифференциального тока)",
            "description": "Белый корпус с фиолетовым переключателем",
            "bullets": [],
        },
        "generation": {"locale": "ru", "fallback_fields": []},
    }
    translator = ProviderTextTranslator(_CountingProvider())
    locales = {item["locale"]: item for item in build_locales(payload, profile=load_profile(), translator=translator)}
    assert locales["en"]["is_original"] is True
    assert locales["en"]["title"] == "Leakage Circuit Breaker"
    assert locales["ru"]["title"] == "УЗО (выключатель дифференциального тока)"
    assert locales["ru"]["description"] == "Белый корпус с фиолетовым переключателем"
    assert locales["ru"]["original_title"] == "Leakage Circuit Breaker"
    assert locales["ru"]["fields"]["translation_status"] == "TRANSLATED"
    assert "ru" not in calls
    assert "zh-CN" in calls


def test_translation_failure_logs_warning(monkeypatch: pytest.MonkeyPatch) -> None:
    """Ошибка провайдера при переводе логируется как warning, а не теряется молча."""
    warnings: list[str] = []
    monkeypatch.setattr(
        "app.services.localization.logger.warning",
        lambda msg, *args: warnings.append(msg % args),
    )
    failing = ProviderTextTranslator(_Provider(RuntimeError("402 Payment Required")))
    locales = {i["locale"]: i for i in build_locales(_payload(), profile=load_profile(), translator=failing)}

    assert locales["en"]["fields"]["translation_status"] == "TEMPLATE"
    assert any("Ошибка перевода (ru -> en): RuntimeError: 402 Payment Required" in item for item in warnings)


def test_categorize_returns_localized_path_for_selected_locale() -> None:
    """Детерминированная категоризация возвращает путь категории на выбранном языке карточки."""
    from app.agents.card_content.categorize import categorize

    profile = load_profile()
    facts = {"title": "Beats Wireless Headphones"}
    assert categorize(facts, profile, locale="ru").path == "Электроника / Гаджеты и устройства"
    assert categorize(facts, profile, locale="en").path == "Electronics / Gadgets & Devices"
    assert categorize(facts, profile, locale="zh-CN").path == "电子产品 / 数码设备"

    unknown = {"title": "Неизвестный товар XYZ"}
    assert categorize(unknown, profile, locale="ru").path == "Без категории"
    assert categorize(unknown, profile, locale="en").path == "Uncategorized"
    assert categorize(unknown, profile, locale="zh-CN").path == "未分类"


def test_build_locales_populates_localized_category_path() -> None:
    """Локали карточки содержат category_path на языке каждой локали (из правил или через переводчик)."""
    profile = load_profile()
    payload = _payload()
    payload["category"] = {"code": "ELECTRONICS.DEVICES", "path": "Электроника / Гаджеты и устройства"}
    locales = {item["locale"]: item for item in build_locales(payload, profile=profile)}
    assert locales["ru"]["fields"]["category_path"] == "Электроника / Гаджеты и устройства"
    assert locales["en"]["fields"]["category_path"] == "Electronics / Gadgets & Devices"
    assert locales["zh-CN"]["fields"]["category_path"] == "电子产品 / 数码设备"

    class _CategoryTranslator:
        def translate(self, *, text: str, source_language: str, target_language: str) -> str:
            del source_language
            return f"[{target_language}] {text}"

    generated_payload = _payload()
    generated_payload["category"] = {"code": "GENERATED", "path": "Электроника / Наушники"}
    generated_payload["generation"] = {"locale": "ru", "fallback_fields": []}
    gen_locales = {
        item["locale"]: item
        for item in build_locales(generated_payload, profile=profile, translator=_CategoryTranslator())
    }
    assert gen_locales["ru"]["fields"]["category_path"] == "Электроника / Наушники"
    assert gen_locales["en"]["fields"]["category_path"] == "[en] Электроника / Наушники"
    assert gen_locales["zh-CN"]["fields"]["category_path"] == "[zh-CN] Электроника / Наушники"


def test_build_locales_translates_category_suggestions() -> None:
    """Варианты категории локализуются в каждой локали, а путь исходного языка остаётся как есть."""

    class _CategoryTranslator:
        def translate(self, *, text: str, source_language: str, target_language: str) -> str:
            del source_language
            return f"[{target_language}] {text}"

    profile = load_profile()
    payload = _payload()
    payload["category"] = {
        "code": "GENERATED",
        "path": "Электроника / Наушники",
        "origin": "GENERATED",
        "suggestions": [
            {"code": "GENERATED", "path": "Электроника / Наушники", "origin": "GENERATED"},
            {"code": "EXTERNAL_WEB", "path": "Аудиотехника / Беспроводные наушники", "origin": "EXTERNAL_WEB"},
        ],
    }
    payload["generation"] = {"locale": "ru", "fallback_fields": []}
    locales = {
        item["locale"]: item for item in build_locales(payload, profile=profile, translator=_CategoryTranslator())
    }
    assert locales["en"]["fields"]["category_suggestions"] == {
        "0": "[en] Электроника / Наушники",
        "1": "[en] Аудиотехника / Беспроводные наушники",
    }
    assert locales["zh-CN"]["fields"]["category_suggestions"] == {
        "0": "[zh-CN] Электроника / Наушники",
        "1": "[zh-CN] Аудиотехника / Беспроводные наушники",
    }
    # В исходной локали (ru) пути вариантов уже на русском и не переводятся.
    assert "category_suggestions" not in locales["ru"]["fields"]


def test_listing_draft_uses_approved_locale_and_localized_category(session: Session, make_card: Any) -> None:
    """Публикация использует язык, на котором карточка была одобрена (включая ручные правки и категорию)."""
    from app.config import Settings
    from app.schemas.enums import ApprovalStatus
    from app.services.card_versioning import decide_card, edit_card
    from app.services.marketplace_publishing.draft_builder import build_listing_draft_from_card

    card = make_card({"title": "Beats Wireless Headphones", "price": "25000", "currency": "RUB"})
    edited = edit_card(
        session,
        card.card_id,
        expected_version=card.version,
        expected_fingerprint=card.fingerprint,
        locale_edits={
            "ru": {"title": "Наушники Beats (RU правка)", "description": "Описание RU"},
            "zh-CN": {"title": "Beats 无线耳机 (ZH правка)", "description": "中文描述"},
        },
    ).card
    approved = decide_card(
        session,
        edited.card_id,
        decision=ApprovalStatus.APPROVED,
        version=edited.version,
        fingerprint=edited.fingerprint,
        locale="zh-CN",
    )
    draft = build_listing_draft_from_card(session, approved, Settings(environment="test"))
    assert draft.title == "Beats 无线耳机 (ZH правка)"
    assert draft.description == "中文描述"
    assert draft.categories == ["电子产品 / 数码设备"]


def test_build_locales_translates_bullets_and_attributes_preserving_brand() -> None:
    """При наличии translator буллиты и текстовые атрибуты переводятся на целевую локаль, бренд и коды не меняются."""
    payload = _payload(
        {
            "title": "Office Chair",
            "description": "Ergonomic chair for office",
            "brand": "ErgoMax",
            "model_code": "EM-200",
            "color": "Black",
            "material": "Mesh",
        }
    )
    translator = ProviderTextTranslator(_Provider(lambda p: f"[{p['target_language']}] {p['text']}"))
    locales = {item["locale"]: item for item in build_locales(payload, profile=load_profile(), translator=translator)}

    ru_fields = locales["ru"]["fields"]
    assert ru_fields["attributes"]["brand"] == "ErgoMax"
    # model_code — identity fact, не дублируется в attributes
    assert "model_code" not in ru_fields["attributes"]
    assert payload["facts"]["model_code"] == "EM-200"
    assert ru_fields["attributes"]["color"] == "[ru] Black"
    assert ru_fields["attributes"]["material"] == "[ru] Mesh"
    assert any("[ru] Black" in bullet for bullet in ru_fields["bullets"])
    assert any("[ru] Mesh" in bullet for bullet in ru_fields["bullets"])

    en_fields = locales["en"]["fields"]
    assert en_fields["attributes"]["color"] == "Black"
    assert en_fields["attributes"]["material"] == "Mesh"


def test_batch_translation_uses_single_call_per_locale_and_lazy_ensure(session: Session, make_card: Any) -> None:
    """Батч-перевод делает 1 вызов на локаль, а ensure_card_locale лениво достраивает и кеширует локаль."""
    from app.services.card_versioning import ensure_card_locale, list_locales

    provider = _Provider(lambda p: f"[{p['target_language']}] {p['text']}")
    translator = ProviderTextTranslator(provider)
    payload = _payload(
        {
            "title": "Office Chair",
            "description": "Ergonomic chair for office",
            "color": "Black",
            "material": "Mesh",
        }
    )
    only_ru = build_locales(payload, profile=load_profile(), translator=translator, target_locales=["ru"])
    assert len(only_ru) == 1 and only_ru[0]["locale"] == "ru"
    assert provider.calls == 1

    card = make_card({"title": "Office Chair", "description": "Ergonomic chair", "color": "Black"})
    # Удалим zh-CN, имитируя карточку, созданную только на одной локали.
    for row in list(list_locales(session, card)):
        if row.locale == "zh-CN":
            session.delete(row)
    session.flush()

    provider.calls = 0
    ensure_card_locale(session, card.card_id, "zh-CN", profile=load_profile(), translator=translator)
    assert provider.calls == 1
    assert any(row.locale == "zh-CN" for row in list_locales(session, card))

    # Повторный вызов берёт локаль из кеша БД без обращения к модели.
    ensure_card_locale(session, card.card_id, "zh-CN", profile=load_profile(), translator=translator)
    assert provider.calls == 1


def test_edit_card_queues_pending_category_suggestions_and_ensure_translates_them(
    session: Session, make_card: Any
) -> None:
    """Ручная правка категории ставит pending-переводы вариантов, а ensure_card_locale их допереводит."""
    from app.services.card_versioning import edit_card, ensure_card_locale, list_locales

    card = make_card({"title": "Office Chair", "description": "Ergonomic chair"})
    edited = edit_card(
        session,
        card.card_id,
        locale_edits={"ru": {"title": "Офисное кресло"}},
        category={
            "code": "MANUAL",
            "path": "Офисная мебель",
            "suggestions": [
                {"code": "MANUAL", "path": "Офисная мебель", "origin": "USER_INPUT"},
                {"code": "GENERATED", "path": "Мебель / Кресла", "origin": "GENERATED"},
            ],
        },
    )
    assert edited.created is True

    en_after_edit = next(row for row in list_locales(session, edited.card) if row.locale == "en")
    pending = en_after_edit.fields.get("pending_translations")
    assert isinstance(pending, dict)
    assert pending["category_suggestion:0"] == {"text": "Офисная мебель", "source_locale": "ru"}
    assert pending["category_suggestion:1"] == {"text": "Мебель / Кресла", "source_locale": "ru"}

    translator = ProviderTextTranslator(_Provider(lambda p: f"[{p['target_language']}] {p['text']}"))
    ensure_card_locale(session, card.card_id, "en", profile=load_profile(), translator=translator)

    en_after_ensure = next(row for row in list_locales(session, edited.card) if row.locale == "en")
    assert en_after_ensure.fields["category_suggestions"] == {
        "0": "[en] Офисная мебель",
        "1": "[en] Мебель / Кресла",
    }
    assert "pending_translations" not in en_after_ensure.fields


def test_edit_card_marks_pending_translations_and_ensure_translates_only_changed_fields(
    session: Session, make_card: Any
) -> None:
    """Правки в одной локали ставят pending_translations в других, а ensure_card_locale допереводит только их."""
    from app.services.card_versioning import edit_card, ensure_card_locale, list_locales

    card = make_card({"title": "Office Chair", "description": "Ergonomic chair", "color": "Black"})
    en_before = next(row for row in list_locales(session, card) if row.locale == "en")
    old_en_description = en_before.description

    edited = edit_card(
        session,
        card.card_id,
        field_edits={"title": "Новое кресло", "attributes": {"color": "Красный"}},
        locale_edits={"ru": {"title": "Новое кресло"}},
        category={"code": "MANUAL", "path": "Офисная мебель"},
    )
    assert edited.created is True

    en_after_edit = next(row for row in list_locales(session, edited.card) if row.locale == "en")
    pending = en_after_edit.fields.get("pending_translations")
    assert isinstance(pending, dict)
    assert set(pending.keys()) == {"title", "attr:color", "category_path"}

    provider = _Provider(lambda p: f"[{p['target_language']}] {p['text']}")
    translator = ProviderTextTranslator(provider)

    ensure_card_locale(session, card.card_id, "en", profile=load_profile(), translator=translator)
    assert provider.calls == 1

    en_after_ensure = next(row for row in list_locales(session, edited.card) if row.locale == "en")
    assert en_after_ensure.title == "[en] Новое кресло"
    assert en_after_ensure.description == old_en_description
    assert en_after_ensure.fields["attributes"]["color"] == "[en] Красный"
    assert en_after_ensure.fields["category_path"] == "[en] Офисная мебель"
    assert "pending_translations" not in en_after_ensure.fields

    # Повторное переключение не дергает переводчик.
    ensure_card_locale(session, card.card_id, "en", profile=load_profile(), translator=translator)
    assert provider.calls == 1


def test_ensure_card_locale_keeps_pending_when_translation_fails(session: Session, make_card: Any) -> None:
    """Сбой/отсутствие переводчика не должен снимать очередь: иначе текст навсегда остаётся непереведённым."""
    from app.services.card_versioning import edit_card, ensure_card_locale, list_locales

    card = make_card({"title": "Office Chair", "description": "Ergonomic chair", "color": "Black"})
    edited = edit_card(session, card.card_id, locale_edits={"en": {"description": "Chair for office"}})
    ru_before = next(row for row in list_locales(session, edited.card) if row.locale == "ru")
    pending_before = ru_before.fields.get("pending_translations")
    assert pending_before == {"description": {"text": "Chair for office", "source_locale": "en"}}

    # Провайдер недоступен — очередь должна остаться для следующей попытки.
    failing = ProviderTextTranslator(_Provider(RuntimeError("provider down")))
    ensure_card_locale(session, card.card_id, "ru", profile=load_profile(), translator=failing)
    ru_after_fail = next(row for row in list_locales(session, edited.card) if row.locale == "ru")
    assert ru_after_fail.fields.get("pending_translations") == pending_before
    assert ru_after_fail.description == ru_before.description

    # Без переводчика (translator=None) тоже не снимаем очередь.
    ensure_card_locale(session, card.card_id, "ru", profile=load_profile(), translator=None)
    ru_after_none = next(row for row in list_locales(session, edited.card) if row.locale == "ru")
    assert ru_after_none.fields.get("pending_translations") == pending_before

    # Успешный перевод снимает только выполненное поле.
    ok = ProviderTextTranslator(_Provider(lambda p: f"[{p['target_language']}] {p['text']}"))
    ensure_card_locale(session, card.card_id, "ru", profile=load_profile(), translator=ok)
    ru_after_ok = next(row for row in list_locales(session, edited.card) if row.locale == "ru")
    assert ru_after_ok.description == "[ru] Chair for office"
    assert "pending_translations" not in ru_after_ok.fields


def test_batch_translation_receives_source_languages(session: Session, make_card: Any) -> None:
    """Пакетный перевод получает исходный язык каждого поля, чтобы модель не вернула текст без перевода."""
    from app.services.card_versioning import edit_card, ensure_card_locale, list_locales

    seen: list[dict[str, Any]] = []

    class _SpyProvider:
        provider_name = "spy"

        def generate_structured(self, *, prompt: str, schema_name: str, payload: dict[str, Any]) -> dict[str, Any]:
            del prompt
            seen.append(payload)
            if schema_name == "BatchTranslationResult":
                items = payload["items"]
                return {"items": {key: f"[{payload['target_language']}] {text}" for key, text in items.items()}}
            return {"text": f"[{payload['target_language']}] {payload['text']}"}

    card = make_card({"title": "Office Chair", "description": "Ergonomic chair"})
    edited = edit_card(session, card.card_id, locale_edits={"en": {"description": "Ergonomic chair for office"}})
    translator = ProviderTextTranslator(_SpyProvider())
    ensure_card_locale(session, card.card_id, "ru", profile=load_profile(), translator=translator)

    batch_calls = [payload for payload in seen if "items" in payload]
    assert batch_calls, "ожидался пакетный запрос перевода"
    from app.agents.card_content.generators import LOCALE_LANGUAGE_NAMES

    assert batch_calls[0]["source_languages"] == {"description": LOCALE_LANGUAGE_NAMES["en"]}

    ru_after = next(row for row in list_locales(session, edited.card) if row.locale == "ru")
    assert ru_after.description == "[ru] Ergonomic chair for office"


def test_batch_translation_rejects_echo_for_foreign_language(session: Session, make_card: Any) -> None:
    """Если модель вернула исходный текст без перевода (язык не целевой), pending сохраняется."""
    from app.services.card_versioning import edit_card, ensure_card_locale, list_locales

    class _EchoProvider:
        provider_name = "echo"

        def generate_structured(self, *, prompt: str, schema_name: str, payload: dict[str, Any]) -> dict[str, Any]:
            del prompt
            if schema_name == "BatchTranslationResult":
                return {"items": dict(payload["items"])}
            return {"text": payload["text"]}

    card = make_card({"title": "Office Chair", "description": "Ergonomic chair"})
    edited = edit_card(session, card.card_id, locale_edits={"en": {"description": "Office chair description"}})
    ru_before = next(row for row in list_locales(session, edited.card) if row.locale == "ru")
    pending_before = ru_before.fields.get("pending_translations")
    assert isinstance(pending_before, dict) and "description" in pending_before

    ensure_card_locale(
        session, card.card_id, "ru", profile=load_profile(), translator=ProviderTextTranslator(_EchoProvider())
    )
    ru_after = next(row for row in list_locales(session, edited.card) if row.locale == "ru")
    assert ru_after.description == ru_before.description
    assert ru_after.fields.get("pending_translations") == pending_before


def test_duplicated_description_fact_uses_generated_description_for_other_locales() -> None:
    """Если факт описания повторяет заголовок, остальные локали переводят сгенерированное описание."""
    facts = {"title": "Cabinet + basin", "description": "Cabinet + basin", "price": "10", "currency": "USD"}
    payload = _payload(facts)
    payload["fields"]["description"] = "Комплект включает напольный шкаф и раковину."
    payload["field_origins"]["description"] = "GENERATED"
    payload["generation"]["regenerated_fields"] = ["description"]
    translator = ProviderTextTranslator(_Provider(lambda p: f"[{p['target_language']}] {p['text']}"))

    locales = {item["locale"]: item for item in build_locales(payload, profile=load_profile(), translator=translator)}

    assert locales["ru"]["description"] == "Комплект включает напольный шкаф и раковину."
    for locale in ("en", "zh-CN"):
        assert locales[locale]["description"] == f"[{locale}] Комплект включает напольный шкаф и раковину."


def test_meaningful_description_fact_stays_source_even_with_generated_text() -> None:
    """Осмысленный факт описания не подменяется сгенерированным текстом."""
    facts = {"title": "Office Chair", "description": "Ergonomic chair for office", "price": "10", "currency": "USD"}
    payload = _payload(facts)
    payload["fields"]["description"] = "Сгенерированное описание"
    payload["field_origins"]["description"] = "GENERATED"
    payload["generation"]["regenerated_fields"] = ["description"]
    translator = ProviderTextTranslator(_Provider(lambda p: f"[{p['target_language']}] {p['text']}"))

    locales = {item["locale"]: item for item in build_locales(payload, profile=load_profile(), translator=translator)}

    # В исходной локали регенерация берёт сгенерированное значение, а не факт.
    assert locales["ru"]["description"] == "Сгенерированное описание"
    # for English facts, en is the original locale, so the fact stays verbatim
    assert locales["en"]["description"] == "Ergonomic chair for office"
    assert locales["zh-CN"]["description"] == "[zh-CN] Ergonomic chair for office"


def test_ensure_card_locale_translates_generated_description_when_fact_duplicates_title(
    session: Session, make_card: Any
) -> None:
    """При ensure en/zh-CN описание берётся из сгенерированного ru-описания, а не из дубля title."""
    from sqlalchemy.orm.attributes import flag_modified

    from app.services.card_versioning import ensure_card_locale, list_locales

    card = make_card({"title": "Cabinet + basin", "description": "Cabinet + basin", "price": "10", "currency": "USD"})
    payload = dict(card.payload)
    fields = dict(payload.get("fields") or {})
    fields["description"] = "Комплект включает напольный шкаф и раковину."
    payload["fields"] = fields
    origins = dict(payload.get("field_origins") or {})
    origins["description"] = "GENERATED"
    payload["field_origins"] = origins
    generation = dict(payload.get("generation") or {})
    generation["regenerated_fields"] = ["description"]
    payload["generation"] = generation
    card.payload = payload
    flag_modified(card, "payload")

    # Оставляем только исходную ru-локаль, чтобы ensure строил en/zh-CN с нуля.
    for row in list(list_locales(session, card)):
        if row.locale != "ru":
            session.delete(row)
        else:
            row.description = "Комплект включает напольный шкаф и раковину."
    session.flush()

    provider = _Provider(lambda p: f"[{p['target_language']}] {p['text']}")
    translator = ProviderTextTranslator(provider)
    for locale in ("en", "zh-CN"):
        ensure_card_locale(session, card.card_id, locale, profile=load_profile(), translator=translator)
        row = next(r for r in list_locales(session, card) if r.locale == locale)
        assert row.description != row.title, (locale, row.title, row.description)
