from __future__ import annotations

from collections.abc import Mapping, Sequence
import logging
from typing import Any
from uuid import UUID, uuid4

import httpx
from pydantic import ValidationError

from app.agents.card_content.categorize import (
    changed_fact_keys,
    plan_regeneration,
    resolve_category,
)
from app.agents.card_content.constants import (
    DEFAULT_FACT_ORIGIN,
    FIELD_ORIGIN_POLICY,
    GENERATED_TEXT_FIELDS,
    ORIGIN_GENERATED,
    ORIGIN_USER,
)
from app.agents.card_content.generators import (
    DeterministicCardGenerator,
    ProviderCardGenerator,
    attributes_from_facts,
    clean_facts,
    template_field_origin,
)
from app.agents.card_content.postcheck import semantic_postcheck
from app.agents.card_content.schemas import CardTextGenerator, GeneratedCardFields
from app.agents.contracts import CardContentInput, CardContentResult
from app.domain.card_fingerprint import card_fingerprint, to_jsonable
from app.domain.normalization import format_money_amount, normalize_currency, parse_decimal_amount
from app.enrichment.safe_enrichment import SafeEnrichmentService
from app.schemas.domain import ProductCardVersionContract
from app.services.content_profile import ContentProfileContract, default_content_profile

logger = logging.getLogger(__name__)


class CardContentAgent:
    """Генерирует и инкрементально перегенерирует поля карточки из `confirmed_facts`."""

    def __init__(
        self,
        profile: ContentProfileContract | None = None,
        generator: CardTextGenerator | None = None,
        enrichment_service: SafeEnrichmentService | None = None,
        strict_provider_failures: bool = False,
    ) -> None:
        self.profile = profile or default_content_profile()
        self._generator: CardTextGenerator = generator or DeterministicCardGenerator()
        self._fallback = DeterministicCardGenerator()
        self._enrichment_service = enrichment_service
        self._strict_provider_failures = strict_provider_failures
        self.model_calls = 0

    def _validated_candidate(
        self,
        facts: dict[str, Any],
        fields: Sequence[str],
        locale: str,
        issues: list[dict[str, Any]],
        task_instructions: str | None = None,
    ) -> GeneratedCardFields | None:
        try:
            raw = self._generator.generate(
                facts=facts,
                fields=fields,
                profile=self.profile,
                locale=locale,
                task_instructions=task_instructions,
            )
            return GeneratedCardFields.model_validate(raw)
        except ValidationError as exc:
            issues.append({"code": "AI_SCHEMA_INVALID", "detail": str(exc.error_count())})
            return None
        except (httpx.HTTPError, ValueError) as exc:
            if self._strict_provider_failures:
                raise
            logger.warning("Ошибка провайдера при генерации карточки, откат на шаблон: %s", exc)
            issues.append({"code": "AI_PROVIDER_ERROR", "detail": str(exc)[:200]})
            return None

    def _generate_fields(
        self,
        facts: dict[str, Any],
        fields: Sequence[str],
        locale: str,
        task_instructions: str | None = None,
    ) -> tuple[dict[str, Any], list[dict[str, Any]], list[str], dict[str, str]]:
        """Кандидат → схема → постпроверка → детерминированный fallback для отклонённых полей."""
        issues: list[dict[str, Any]] = []
        limits = self.profile.config.limits
        accepted: dict[str, Any] = {}
        text_origins: dict[str, str] = {}
        pending = list(fields)
        primary_is_model = isinstance(self._generator, ProviderCardGenerator)
        candidate = self._validated_candidate(facts, pending, locale, issues, task_instructions)
        self.model_calls = int(getattr(self._generator, "calls", 0))
        if candidate is not None:
            checked = semantic_postcheck(candidate, pending, facts, limits)
            issues.extend(v.model_dump() for v in checked.violations)
            accepted.update(checked.fields)
            for name in pending:
                if name not in accepted:
                    continue
                text_origins[name] = (
                    ORIGIN_GENERATED if primary_is_model else template_field_origin(name, accepted[name], facts)
                )
            pending = [name for name in pending if name not in accepted]
        fallback_fields: list[str] = []
        if pending:
            raw = self._fallback.generate(
                facts=facts,
                fields=pending,
                profile=self.profile,
                locale=locale,
                task_instructions=task_instructions,
            )
            fallback_candidate = GeneratedCardFields.model_validate(raw)
            checked = semantic_postcheck(fallback_candidate, pending, facts, limits)
            accepted.update(checked.fields)
            fallback_fields = [name for name in pending if name in checked.fields]
            for name in fallback_fields:
                text_origins[name] = template_field_origin(name, accepted[name], facts)
            for name in checked.rejected_fields:
                issues.append({"field": name, "code": "FIELD_UNAVAILABLE"})
        return accepted, issues, fallback_fields, text_origins

    def run(
        self,
        payload: CardContentInput,
        *,
        locale: str = "ru",
        previous: Mapping[str, Any] | None = None,
        fields: Sequence[str] | None = None,
        card_id: UUID | None = None,
        version: int = 1,
    ) -> CardContentResult:
        """Строит версию карточки; при `previous` перегенерирует только затронутые поля."""
        facts = clean_facts(payload.confirmed_facts)
        prev_fields: dict[str, Any] = dict((previous or {}).get("fields") or {})
        origins: dict[str, str] = dict((previous or {}).get("field_origins") or {})
        raw_baselines = (previous or {}).get("field_origin_baselines")
        baselines: dict[str, Any] = dict(raw_baselines) if isinstance(raw_baselines, dict) else {}
        targets = self._resolve_targets(facts, previous=previous, fields=fields, origins=origins)

        generated: dict[str, Any] = {}
        issues: list[dict[str, Any]] = []
        fallback_fields: list[str] = []
        text_origins: dict[str, str] = {}
        if targets:
            generated, issues, fallback_fields, text_origins = self._generate_fields(
                facts, targets, locale, payload.task_instructions
            )

        merged_fields: dict[str, Any] = {
            name: prev_fields[name] for name in GENERATED_TEXT_FIELDS if name in prev_fields
        }
        for name in targets:
            baselines.pop(name, None)
            if name in generated:
                merged_fields[name] = generated[name]
                origins[name] = text_origins[name]
            else:
                merged_fields.pop(name, None)
                origins.pop(name, None)
        merged_fields["attributes"] = attributes_from_facts(facts)
        for key in merged_fields["attributes"]:
            attr_origin = payload.fact_origins.get(key, DEFAULT_FACT_ORIGIN)
            origins[f"attributes.{key}"] = attr_origin
            if attr_origin != ORIGIN_USER:
                baselines.pop(f"attributes.{key}", None)

        category_locked = origins.get("category") == ORIGIN_USER
        if category_locked and previous is not None:
            category = dict(previous.get("category") or {})
        else:
            provider = self._generator.provider if isinstance(self._generator, ProviderCardGenerator) else None
            assignment = resolve_category(
                facts,
                self.profile,
                locale=locale,
                enrichment_service=self._enrichment_service,
                provider=provider,
            )
            category = assignment.model_dump()
            origins["category"] = assignment.origin
            baselines.pop("category", None)
        price = self._price(facts)
        if price is not None:
            price_origin = payload.fact_origins.get("price", DEFAULT_FACT_ORIGIN)
            origins["price"] = price_origin
            if price_origin != ORIGIN_USER:
                baselines.pop("price", None)

        card_payload: dict[str, Any] = {
            "schema_version": 1,
            "facts": facts,
            "fields": merged_fields,
            "field_origins": origins,
            **({"field_origin_baselines": baselines} if baselines else {}),
            "category": category,
            "price": price,
            "media": dict((previous or {}).get("media") or {"primary": None, "excluded": []}),
            "fx": (previous or {}).get("fx"),
            "content_profile": {
                "code": self.profile.code,
                "version": self.profile.version,
                "fingerprint": self.profile.fingerprint,
            },
            "generation": {
                "locale": locale,
                "regenerated_fields": targets,
                "fallback_fields": fallback_fields,
                "issues": issues,
                "field_origin_policy": FIELD_ORIGIN_POLICY,
            },
        }
        contract = ProductCardVersionContract(
            card_id=card_id or uuid4(),
            version=version,
            fingerprint=card_fingerprint(card_payload),
            payload=to_jsonable(card_payload),
        )
        return CardContentResult(card=contract, generated_fields=[name for name in targets if name in generated])

    def _resolve_targets(
        self,
        facts: dict[str, Any],
        *,
        previous: Mapping[str, Any] | None,
        fields: Sequence[str] | None,
        origins: Mapping[str, str],
    ) -> list[str]:
        """Поля для генерации: явные, затронутые изменением фактов либо все."""
        if fields is not None:
            return [name for name in fields if name in GENERATED_TEXT_FIELDS]
        if previous is not None:
            old_facts: Mapping[str, Any] = previous.get("facts") or {}
            return plan_regeneration(changed_fact_keys(old_facts, facts), self.profile, origins)
        return list(GENERATED_TEXT_FIELDS)

    @staticmethod
    def _price(facts: Mapping[str, Any]) -> dict[str, str] | None:
        """Цена карточки: Decimal-строка и ISO 4217 валюта из подтверждённых фактов."""
        amount = parse_decimal_amount(facts.get("price"))
        currency = normalize_currency(str(facts["currency"])) if "currency" in facts else None
        if amount is None or currency is None:
            return None
        return {"amount": format_money_amount(amount, currency), "currency": currency}
