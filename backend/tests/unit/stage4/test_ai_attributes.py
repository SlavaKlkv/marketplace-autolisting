"""Тесты AiAttributeGenerator."""

from typing import Any
from uuid import uuid4

import pytest

from app.enrichment.ai_attributes import AiAttributeGenerator
from app.schemas.enums import AssociationStatus, EvidenceSourceType

JOB, PRODUCT = uuid4(), uuid4()


class FakeProvider:
    provider_name = "fake"

    def __init__(self, response: dict[str, Any]) -> None:
        self.response = response
        self.calls: list[dict[str, Any]] = []

    def generate_structured(self, *, prompt: str, schema_name: str, payload: dict[str, Any]) -> dict[str, Any]:
        self.calls.append({"prompt": prompt, "schema": schema_name, "payload": payload})
        return self.response


def _gen(generator: AiAttributeGenerator, fields: list[str]) -> list[dict[str, Any]]:
    return generator.generate(
        processing_job_id=JOB,
        product_id=PRODUCT,
        confirmed_facts={"title": "Стул", "color": "чёрный"},
        target_fields=fields,
    )


def test_disabled_returns_empty_without_calling_provider() -> None:
    provider = FakeProvider({"description": "text"})
    assert _gen(AiAttributeGenerator(provider, enabled=False), ["description"]) == []
    assert provider.calls == []


def test_enabled_without_provider_returns_empty() -> None:
    assert _gen(AiAttributeGenerator(None, enabled=True), ["description"]) == []


def test_candidates_for_descriptive_fields_only() -> None:
    provider = FakeProvider({"description": "<b>Удобный</b> стул для офиса", "style": "минимализм"})
    generator = AiAttributeGenerator(provider, enabled=True)
    result = _gen(generator, ["description", "style", "description"])
    assert {c["target_field"] for c in result} == {"description", "style"}
    for candidate in result:
        assert candidate["source_type"] == EvidenceSourceType.AI_GENERATED
        assert candidate["association_status"] == AssociationStatus.CANDIDATE
        assert candidate["linked_entity_id"] == PRODUCT
    assert result[0]["raw_value"] == "Удобный стул для офиса"
    assert provider.calls[0]["payload"]["fields"] == ["description", "style"]
    assert "untrusted_external_content" in provider.calls[0]["payload"]["facts"]
    assert generator.last_rejected == []


@pytest.mark.parametrize(
    "field", ["price", "source_price_amount", "gtin", "EAN", "barcode", "width_mm", "weight", "dimensions", "volume"]
)
def test_denied_fields(field: str) -> None:
    provider = FakeProvider({field: "что-то"})
    generator = AiAttributeGenerator(provider, enabled=True)
    assert _gen(generator, [field]) == []
    assert generator.last_rejected == [{"target_field": field, "reason": "FIELD_DENIED"}]
    assert provider.calls == []


def test_non_descriptive_field_rejected() -> None:
    generator = AiAttributeGenerator(FakeProvider({}), enabled=True)
    assert _gen(generator, ["warranty"]) == []
    assert generator.last_rejected == [{"target_field": "warranty", "reason": "FIELD_NOT_DESCRIPTIVE"}]


def test_response_filtering() -> None:
    provider = FakeProvider(
        {
            "description": "Цена всего 1 500 руб",
            "short_description": "Размер 120x60",
            "keywords": "артикул 4006381333931",
            "seo_title": ["list"],
            "style": "   ",
            "features": "вес 5 кг",
            "price": "10",
            "use_case": "для офиса",
        }
    )
    generator = AiAttributeGenerator(provider, enabled=True)
    result = _gen(
        generator, ["description", "short_description", "keywords", "seo_title", "style", "features", "use_case"]
    )
    assert [c["target_field"] for c in result] == ["use_case"]
    reasons = {r["target_field"]: r["reason"] for r in generator.last_rejected}
    assert reasons == {
        "description": "PRICE_IN_VALUE",
        "short_description": "DIMENSIONS_IN_VALUE",
        "keywords": "GTIN_LIKE_IN_VALUE",
        "seo_title": "VALUE_NOT_TEXT",
        "style": "VALUE_NOT_TEXT",
        "features": "DIMENSIONS_IN_VALUE",
        "price": "FIELD_NOT_REQUESTED",
    }
