"""Card Content Agent: схема extra=forbid, семантическая постпроверка, слияние подтверждённых фактов."""

from __future__ import annotations

from typing import Any
from uuid import uuid4

from pydantic import ValidationError
import pytest

from app.agents.card_content import (
    GENERATED_TEXT_FIELDS,
    CardContentAgent,
    DeterministicCardGenerator,
    GeneratedCardFields,
    ProviderCardGenerator,
    categorize,
    changed_fact_keys,
    extract_numbers,
    plan_regeneration,
    semantic_postcheck,
)
from app.agents.contracts import CardContentInput
from app.services.content_profile import CategoryRule, ContentLimits
from tests.unit.stage5.conftest import load_profile

FACTS: dict[str, Any] = {
    "title": "Кресло офисное Comfort",
    "brand": "Ergo",
    "model_code": "EC-100",
    "color": "чёрный",
    "dimensions": "60x60x120 см",
    "price": "1200.50",
    "currency": "RUB",
}
LIMITS = ContentLimits()


def _input(facts: dict[str, Any] | None = None, **kwargs: Any) -> CardContentInput:
    return CardContentInput(processing_job_id=uuid4(), product_id=uuid4(), confirmed_facts=facts or FACTS, **kwargs)


class _FakeProvider:
    provider_name = "fake"

    def __init__(self, response: dict[str, Any]) -> None:
        self.response = response
        self.calls = 0

    def generate_structured(self, *, prompt: str, schema_name: str, payload: dict[str, Any]) -> dict[str, Any]:
        self.calls += 1
        assert schema_name == "GeneratedCardFields"
        assert payload["facts"]["brand"] == "Ergo"
        return self.response


def test_schema_forbids_extra_keys() -> None:
    """Схема ответа генератора отклоняет любые лишние ключи."""
    with pytest.raises(ValidationError):
        GeneratedCardFields.model_validate({"title": "x", "warranty_years": 10})


def test_deterministic_generation_uses_only_confirmed_facts() -> None:
    result = CardContentAgent(load_profile()).run(_input())
    payload = result.card.payload
    assert payload["fields"]["title"] == "Ergo Кресло офисное Comfort EC-100"
    assert set(result.generated_fields) == set(GENERATED_TEXT_FIELDS)
    assert payload["fields"]["attributes"]["color"] == "чёрный"
    assert payload["price"] == {"amount": "1200.50", "currency": "RUB"}
    assert payload["category"]["code"] == "HOME.FURNITURE"
    assert payload["field_origins"]["category"] == "DETERMINISTIC"
    assert payload["field_origins"]["title"] == "DETERMINISTIC"
    assert payload["field_origins"]["description"] == "DETERMINISTIC"
    assert payload["field_origins"]["short_description"] == "DETERMINISTIC"
    assert payload["field_origins"]["bullets"] == "DETERMINISTIC"
    assert payload["generation"]["field_origin_policy"] == "producer"
    assert payload["field_origins"]["attributes.color"] == "SOURCE_DOCUMENT"
    assert result.card.approval_status.value == "PENDING"
    assert len(result.card.fingerprint) == 64


def test_provider_output_with_unconfirmed_number_is_rejected_and_replaced() -> None:
    """Выдуманное число в тексте ИИ отклоняется постпроверкой; поле берётся из шаблона по фактам."""
    provider = _FakeProvider({"title": "Кресло Comfort на 10 лет", "used_facts": ["title"]})
    agent = CardContentAgent(load_profile(), generator=ProviderCardGenerator(provider))
    result = agent.run(_input())
    assert result.card.payload["fields"]["title"] == "Ergo Кресло офисное Comfort EC-100"
    issues = result.card.payload["generation"]["issues"]
    assert any(i["code"] == "UNCONFIRMED_NUMBER" and i["field"] == "title" for i in issues)
    assert "title" in result.card.payload["generation"]["fallback_fields"]
    assert result.card.payload["field_origins"]["title"] == "DETERMINISTIC"
    assert agent.model_calls == 1


def test_provider_valid_text_is_accepted() -> None:
    provider = _FakeProvider(
        {
            "title": "Кресло офисное Comfort EC-100",
            "short_description": "Кресло Ergo, цвет чёрный",
            "description": "Размеры 60x60x120 см.",
            "bullets": ["Цвет: чёрный"],
            "attributes": {"color": "чёрный"},
            "used_facts": ["color", "title"],
        }
    )
    result = CardContentAgent(load_profile(), generator=ProviderCardGenerator(provider)).run(_input())
    assert result.card.payload["fields"]["title"] == "Кресло офисное Comfort EC-100"
    assert result.card.payload["field_origins"]["title"] == "GENERATED"
    assert result.card.payload["field_origins"]["description"] == "GENERATED"
    assert result.card.payload["generation"]["fallback_fields"] == []
    assert result.card.payload["generation"]["issues"] == []


def test_verbatim_catalog_text_is_marked_as_source_document() -> None:
    """Дословное название и описание остаются фактом каталога, склейка характеристик — правилом."""
    facts = {
        "title": "Ergo Comfort",
        "brand": "Ergo",
        "color": "чёрный",
        "description": "Готовое описание из каталога",
    }
    payload = CardContentAgent(load_profile()).run(_input(facts)).card.payload
    assert payload["fields"]["title"] == "Ergo Comfort"
    assert payload["fields"]["description"] == "Готовое описание из каталога"
    assert payload["field_origins"]["title"] == "SOURCE_DOCUMENT"
    assert payload["field_origins"]["description"] == "SOURCE_DOCUMENT"
    assert payload["field_origins"]["bullets"] == "DETERMINISTIC"
    assert payload["field_origins"]["short_description"] == "DETERMINISTIC"


def test_legacy_generated_label_follows_template_text() -> None:
    """Старые карточки с меткой модели получают источник шаблона, если текст с ним совпадает."""
    from app.agents.card_content.generators import reconcile_generated_text_origins

    profile = load_profile()
    payload = CardContentAgent(profile).run(_input()).card.payload
    legacy = {
        "title": "GENERATED",
        "description": "GENERATED",
        "short_description": "GENERATED",
        "bullets": "GENERATED",
    }
    reconciled = reconcile_generated_text_origins(
        legacy,
        fields=payload["fields"],
        facts=payload["facts"],
        profile=profile,
    )
    assert reconciled["title"] == "DETERMINISTIC"
    assert reconciled["description"] == "DETERMINISTIC"
    kept = reconcile_generated_text_origins(
        {"title": "GENERATED"},
        fields={"title": "Текст, который написала модель"},
        facts=payload["facts"],
        profile=profile,
    )
    assert kept["title"] == "GENERATED"


def test_provider_schema_violation_falls_back_to_template() -> None:
    provider = _FakeProvider({"title": "x", "hallucinated": True})
    result = CardContentAgent(load_profile(), generator=ProviderCardGenerator(provider)).run(_input())
    codes = [i["code"] for i in result.card.payload["generation"]["issues"]]
    assert "AI_SCHEMA_INVALID" in codes
    assert result.card.payload["fields"]["title"].startswith("Ergo")


def test_postcheck_drops_unconfirmed_attributes_and_unknown_references() -> None:
    candidate = GeneratedCardFields(
        title="Кресло Comfort",
        attributes={"color": "красный", "material": "кожа", "brand": "Ergo"},
        used_facts=["color", "fake_fact"],
    )
    checked = semantic_postcheck(candidate, ["title"], FACTS, LIMITS)
    assert checked.dropped_attributes == ["color", "material"]
    codes = {(v.field, v.code) for v in checked.violations}
    assert ("*", "UNKNOWN_FACT_REFERENCE") in codes
    assert ("attributes.color", "UNCONFIRMED_ATTRIBUTE") in codes
    assert checked.fields == {"title": "Кресло Comfort"}


def test_postcheck_blocks_unverifiable_claims_unless_confirmed() -> None:
    candidate = GeneratedCardFields(description="Лучший выбор, гарантия качества")
    checked = semantic_postcheck(candidate, ["description"], FACTS, LIMITS)
    assert checked.rejected_fields == ["description"]
    assert checked.violations[0].code == "UNVERIFIABLE_CLAIM"
    # Гарантия допустима, когда это подтверждённый факт
    facts = {**FACTS, "warranty": "2 года"}
    ok = semantic_postcheck(GeneratedCardFields(description="Гарантия: 2 года"), ["description"], facts, LIMITS)
    assert ok.fields == {"description": "Гарантия: 2 года"}


def test_postcheck_length_and_bullets() -> None:
    limits = ContentLimits(title_max_length=10, bullets_max=2, bullet_max_length=10)
    candidate = GeneratedCardFields(
        title="Слишком длинный заголовок", bullets=["Цвет: чёрный", "ok", "третий", "не попадёт 99"]
    )
    checked = semantic_postcheck(candidate, ["title", "bullets", "short_description"], FACTS, limits)
    assert "title" in checked.rejected_fields and "short_description" in checked.rejected_fields
    assert checked.fields["bullets"] == ["ok"]
    assert {v.code for v in checked.violations} == {"LENGTH_EXCEEDED"}
    empty = semantic_postcheck(GeneratedCardFields(bullets=["выдумка 777"]), ["bullets"], FACTS, LIMITS)
    assert empty.rejected_fields == ["bullets"]


def test_extract_numbers_normalizes_formats() -> None:
    assert extract_numbers("1 200,50 и 5.0 и 007") == {"1200.5", "5", "7"}


def test_incremental_regeneration_touches_only_dependent_fields() -> None:
    agent = CardContentAgent(load_profile())
    first = agent.run(_input())
    changed = {**FACTS, "color": "белый"}
    second = agent.run(_input(changed), previous=first.card.payload, version=2)
    # color влияет на short_description/description/bullets, но не на title
    assert "title" not in second.generated_fields
    assert set(second.generated_fields) == {"short_description", "description", "bullets"}
    assert second.card.payload["fields"]["title"] == first.card.payload["fields"]["title"]
    assert "белый" in second.card.payload["fields"]["bullets"][0]
    assert second.card.fingerprint != first.card.fingerprint
    # Без изменений фактов перегенерировать нечего
    same = agent.run(_input(), previous=first.card.payload)
    assert same.generated_fields == []
    assert same.card.fingerprint == first.card.fingerprint


def test_user_edited_fields_are_locked_during_regeneration() -> None:
    agent = CardContentAgent(load_profile())
    payload = agent.run(_input()).card.payload
    payload["fields"]["title"] = "Моя правка"
    payload["field_origins"]["title"] = "USER_INPUT"
    payload["field_origins"]["category"] = "USER_INPUT"
    payload["category"] = {"code": "MANUAL", "path": "Вручную"}
    result = agent.run(_input({**FACTS, "brand": "NewBrand"}), previous=payload)
    assert result.card.payload["fields"]["title"] == "Моя правка"
    assert result.card.payload["category"]["code"] == "MANUAL"
    assert "title" not in result.generated_fields
    # Явный запрос пользователя перегенерирует и заблокированное поле
    forced = agent.run(_input({**FACTS, "brand": "NewBrand"}), previous=payload, fields=["title"])
    assert forced.card.payload["fields"]["title"].startswith("NewBrand")


def test_plan_and_diff_helpers() -> None:
    profile = load_profile()
    assert changed_fact_keys({"a": 1, "b": 2}, {"a": 1, "b": 3, "c": 4}) == {"b", "c"}
    assert plan_regeneration({"model_code"}, profile) == ["title", "description"]
    assert plan_regeneration({"unknown"}, profile) == []


def test_categorize_uses_keywords_and_fallback() -> None:
    profile = load_profile()
    assert categorize({"title": "Умывальник Sink pro"}, profile).code == "HOME.PLUMBING"
    fallback = categorize({"title": "Нечто"}, profile)
    assert fallback.code == "UNCATEGORIZED"
    # Две сработавшие группы: побеждает правило с большим числом совпадений
    profile.config.categories = [
        CategoryRule(code="A", path="A", keywords=["стол"]),
        CategoryRule(code="B", path="B", keywords=["стол", "письменный"]),
    ]
    assert categorize({"title": "Стол письменный"}, profile).code == "B"


def test_deterministic_generator_localizes_labels_and_truncates() -> None:
    profile = load_profile()
    profile.config.limits = ContentLimits(title_max_length=12, short_description_max_length=20)
    out = DeterministicCardGenerator().generate(
        facts={"title": "Очень длинное название товара", "color": "black"},
        fields=["title", "short_description", "description", "bullets"],
        profile=profile,
        locale="zh-CN",
    )
    assert len(out["title"]) <= 12
    assert out["bullets"] == ["颜色: black"]
    assert out["description"].endswith("颜色: black")
    unknown_locale = DeterministicCardGenerator().generate(
        facts={"title": "T", "color": "black"}, fields=["bullets"], profile=profile, locale="de"
    )
    assert unknown_locale["bullets"] == ["Цвет: black"]


def test_deterministic_generator_does_not_duplicate_brand_in_title() -> None:
    profile = load_profile()
    out = DeterministicCardGenerator().generate(
        facts={"brand": "Catalog", "title": "Catalog page 35", "sku": "P0035"},
        fields=["title", "description"],
        profile=profile,
        locale="en",
    )
    assert out["title"] == "Catalog page 35"
    with_brand = DeterministicCardGenerator().generate(
        facts={"brand": "QIXIN", "title": "Bathroom cabinet — page 12"},
        fields=["title"],
        profile=profile,
        locale="en",
    )
    assert with_brand["title"] == "QIXIN Bathroom cabinet — page 12"


def test_provider_receives_task_instructions_when_present_and_skips_blank() -> None:
    captured: list[tuple[str, dict[str, Any]]] = []

    class _CapturingProvider:
        provider_name = "capture"

        def generate_structured(self, *, prompt: str, schema_name: str, payload: dict[str, Any]) -> dict[str, Any]:
            assert schema_name == "GeneratedCardFields"
            captured.append((prompt, payload))
            return {"title": "Кресло офисное Comfort EC-100", "used_facts": ["title"]}

    provider = _CapturingProvider()
    CardContentAgent(load_profile(), generator=ProviderCardGenerator(provider)).run(
        _input(task_instructions="  выделить бренд Ergo  "),
        fields=["title"],
    )
    CardContentAgent(load_profile(), generator=ProviderCardGenerator(provider)).run(
        _input(task_instructions="   "),
        fields=["title"],
    )
    assert "выделить бренд Ergo" in captured[0][0]
    assert captured[0][1]["task_instructions"] == "выделить бренд Ergo"
    assert "task_instructions" not in captured[1][1]


def test_provider_http_error_falls_back_to_template() -> None:
    """Сетевая/HTTP-ошибка провайдера фиксируется в issues и откатывается на шаблон без падения."""
    import httpx

    class _FailingProvider:
        provider_name = "openrouter"

        def generate_structured(self, *, prompt: str, schema_name: str, payload: dict[str, Any]) -> dict[str, Any]:
            del prompt, schema_name, payload
            raise httpx.ConnectError("upstream down")

    result = CardContentAgent(load_profile(), generator=ProviderCardGenerator(_FailingProvider())).run(_input())
    codes = [i["code"] for i in result.card.payload["generation"]["issues"]]
    assert "AI_PROVIDER_ERROR" in codes
    assert result.card.payload["fields"]["title"].startswith("Ergo")


def test_provider_prompt_specifies_target_language_and_brand_preservation() -> None:
    """Промпт генератора требует выбранный язык и сохранение брендов/кодов без перевода."""
    captured: list[tuple[str, dict[str, Any]]] = []

    class _CapturingProvider:
        provider_name = "capture"

        def generate_structured(self, *, prompt: str, schema_name: str, payload: dict[str, Any]) -> dict[str, Any]:
            captured.append((prompt, payload))
            return {"title": "Автоматический выключатель дифференциального тока", "used_facts": ["title"]}

    generator = ProviderCardGenerator(_CapturingProvider())
    generator.generate(
        facts={"title": "Leakage Circuit Breaker", "brand": "Schneider Electric"},
        fields=["title", "description"],
        profile=load_profile(),
        locale="ru",
    )
    prompt_text, req_payload = captured[0]
    assert "русском языке (ru)" in prompt_text
    assert "для маркетплейсов" in prompt_text
    assert "без рекламных штампов" in prompt_text
    assert "брендов" in prompt_text
    assert "Поле title" in prompt_text
    assert "НЕ включай в title бренд" in prompt_text
    assert "Поле description" in prompt_text
    assert "Без тавтологии" in prompt_text
    assert "не дублируй в нём артикул" in prompt_text
    assert req_payload["locale"] == "ru"

    generator.generate(
        facts={"title": "Leakage Circuit Breaker"},
        fields=["title"],
        profile=load_profile(),
        locale="ru",
    )
    title_only_prompt, _ = captured[1]
    assert "Поле title" in title_only_prompt
    assert "Поле description" not in title_only_prompt

    generator.generate(
        facts={"title": "Leakage Circuit Breaker"},
        fields=["description"],
        profile=load_profile(),
        locale="ru",
    )
    description_only_prompt, _ = captured[2]
    assert "Поле description" in description_only_prompt
    assert "Поле title" not in description_only_prompt


def test_source_context_is_excluded_from_attributes_but_kept_in_facts() -> None:
    """Скрытое поле source_context помогает генерации текста, но не попадает в характеристики карточки."""
    facts = {
        **FACTS,
        "source_context": "Собственная пресс-форма, встроенная интеллектуальная подсветка с защитой от запотевания",
    }
    result = CardContentAgent(load_profile()).run(_input(facts))
    payload = result.card.payload
    assert "source_context" in payload["facts"]
    assert "source_context" not in payload["fields"]["attributes"]


def test_resolve_category_prefers_web_enrichment_over_llm_and_sets_origin() -> None:
    """Если детерминированное правило не сработало, сначала ищем категорию в сети и помечаем EXTERNAL_WEB."""
    from app.agents.card_content import CATEGORY_FIELD_ALIASES, ORIGIN_EXTERNAL_WEB, resolve_category
    from app.enrichment.safe_enrichment import SafeEnrichmentService
    from app.enrichment.url_policy import UrlPolicy

    class _FakeSearch:
        provider_name = "fake-search"

        def search(self, *, query: str, limit: int = 5) -> list[dict[str, Any]]:
            del query, limit
            return [
                {"url": "https://shop-a.example/item", "title": "Товар A"},
                {"url": "https://shop-b.example/item", "title": "Товар B"},
            ]

    class _FakeFetcher:
        def fetch_excerpt(self, *, url: str) -> dict[str, Any]:
            if "shop-a" in url:
                return {
                    "url": url,
                    "domain": "shop-a.example",
                    "excerpt": "Категория: Спорт и отдых / Туризм / Палатки",
                }
            return {"url": url, "domain": "shop-b.example", "excerpt": "Category: Outdoor / Camping / Tents"}

    class _UnusedProvider:
        provider_name = "unused"

        def generate_structured(self, *, prompt: str, schema_name: str, payload: dict[str, Any]) -> dict[str, Any]:
            raise AssertionError("LLM не должна вызываться, если категория найдена в открытых источниках")

    enrichment = SafeEnrichmentService(
        search=_FakeSearch(),
        fetcher=_FakeFetcher(),
        policy=UrlPolicy(resolver=lambda _host: ["93.184.216.34"]),
        external_search_enabled=True,
        field_aliases=CATEGORY_FIELD_ALIASES,
    )
    assignment = resolve_category(
        {"title": "Туристическая палатка Alpine 3P"},
        load_profile(),
        locale="ru",
        enrichment_service=enrichment,
        provider=_UnusedProvider(),
    )
    assert assignment.code == ORIGIN_EXTERNAL_WEB
    assert assignment.origin == ORIGIN_EXTERNAL_WEB
    assert assignment.path == "Спорт и отдых / Туризм / Палатки"
    assert len(assignment.suggestions) == 2
    assert assignment.suggestions[0].source_domain == "shop-a.example"
    assert assignment.suggestions[1].source_domain == "shop-b.example"


def test_resolve_category_falls_back_to_llm_when_web_empty() -> None:
    """Если детерминированное правило и открытые источники не нашли категорию — генерируем через LLM."""
    from app.agents.card_content import CATEGORY_FIELD_ALIASES, ORIGIN_GENERATED, resolve_category
    from app.enrichment.safe_enrichment import SafeEnrichmentService
    from app.enrichment.url_policy import UrlPolicy

    class _EmptySearch:
        provider_name = "empty"

        def search(self, *, query: str, limit: int = 5) -> list[dict[str, Any]]:
            del query, limit
            return []

    class _EmptyFetcher:
        def fetch_excerpt(self, *, url: str) -> dict[str, Any]:
            return {"url": url, "domain": "example.com", "excerpt": ""}

    class _CategoryProvider:
        provider_name = "fake-llm"

        def generate_structured(self, *, prompt: str, schema_name: str, payload: dict[str, Any]) -> dict[str, Any]:
            assert schema_name == "GeneratedCategory"
            assert payload["locale"] == "ru"
            return {
                "path": "Спорт и отдых / Туризм / Палатки",
                "alternatives": ["Товары для кемпинга / Палатки"],
            }

    enrichment = SafeEnrichmentService(
        search=_EmptySearch(),
        fetcher=_EmptyFetcher(),
        policy=UrlPolicy(),
        external_search_enabled=True,
        field_aliases=CATEGORY_FIELD_ALIASES,
    )
    assignment = resolve_category(
        {"title": "Туристическая палатка Alpine 3P"},
        load_profile(),
        locale="ru",
        enrichment_service=enrichment,
        provider=_CategoryProvider(),
    )
    assert assignment.code == ORIGIN_GENERATED
    assert assignment.origin == ORIGIN_GENERATED
    assert assignment.path == "Спорт и отдых / Туризм / Палатки"
    assert [s.path for s in assignment.suggestions] == [
        "Спорт и отдых / Туризм / Палатки",
        "Товары для кемпинга / Палатки",
    ]


def test_resolve_category_uses_source_document_fact_when_no_web_or_llm() -> None:
    """Без веб-обогащения и LLM используется категория из исходного документа (SOURCE_DOCUMENT)."""
    from app.agents.card_content import resolve_category

    assignment = resolve_category(
        {"title": "Туристическая палатка Alpine 3P", "category": "Туризм / Палатки"},
        load_profile(),
    )
    assert assignment.code == "SOURCE_DOCUMENT"
    assert assignment.origin == "SOURCE_DOCUMENT"
    assert assignment.path == "Туризм / Палатки"
