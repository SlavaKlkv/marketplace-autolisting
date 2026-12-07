"""Опциональная AI-генерация описательных атрибутов (только при включённом флаге)."""

import re
from typing import Any
from uuid import UUID, uuid4

from app.enrichment.sanitize import sanitize_excerpt, wrap_untrusted
from app.providers.contracts import ModelProvider
from app.schemas.enums import AssociationStatus, EvidenceSourceType

# Разрешены только описательные поля; всё остальное (включая цены, GTIN, габариты) отклоняется
DESCRIPTIVE_FIELDS = frozenset(
    {"description", "short_description", "bullet_points", "keywords", "seo_title", "style", "use_case", "features"}
)
DENIED_FIELD_TOKENS = (
    "price",
    "gtin",
    "ean",
    "barcode",
    "width",
    "height",
    "length",
    "depth",
    "weight",
    "dimension",
    "size",
    "volume",
)
_PRICE_RE = re.compile(r"[$€£₽¥]\s*\d|\d\s*(?:[$€£₽¥]|руб|usd|eur|rub)\b", re.IGNORECASE)
_LONG_DIGITS_RE = re.compile(r"\d{8,}")
_DIMENSIONS_RE = re.compile(r"\d+(?:[.,]\d+)?\s*(?:[x×х*]|мм|см|cm|mm|кг|kg)\s*\d*", re.IGNORECASE)
SCHEMA_NAME = "descriptive_attributes_v1"
_PROMPT = "Сформируй только описательные атрибуты по подтверждённым фактам. Не выдумывай цены, GTIN и размеры."


def _denied_field(name: str) -> bool:
    """Поле связано с ценой, GTIN или габаритами."""
    lowered = name.lower()
    return any(token in lowered for token in DENIED_FIELD_TOKENS)


def _forbidden_value(value: str) -> str | None:
    """Возвращает причину, если значение содержит цену, GTIN-подобное число или размеры."""
    if _PRICE_RE.search(value):
        return "PRICE_IN_VALUE"
    if _LONG_DIGITS_RE.search(value):
        return "GTIN_LIKE_IN_VALUE"
    if _DIMENSIONS_RE.search(value):
        return "DIMENSIONS_IN_VALUE"
    return None


class AiAttributeGenerator:
    """Генерирует кандидаты AI_GENERATED/CANDIDATE; при выключенном флаге всегда возвращает []."""

    def __init__(self, provider: ModelProvider | None, *, enabled: bool) -> None:
        self._provider = provider
        self._enabled = enabled
        self.last_rejected: list[dict[str, Any]] = []

    def generate(
        self,
        *,
        processing_job_id: UUID,
        product_id: UUID,
        confirmed_facts: dict[str, Any],
        target_fields: list[str],
    ) -> list[dict[str, Any]]:
        """Возвращает кандидатов только по описательным полям; отклонённые попадают в `last_rejected`."""
        self.last_rejected = []
        if not self._enabled or self._provider is None:
            return []
        allowed: list[str] = []
        for name in dict.fromkeys(target_fields):
            if _denied_field(name):
                self.last_rejected.append({"target_field": name, "reason": "FIELD_DENIED"})
            elif name not in DESCRIPTIVE_FIELDS:
                self.last_rejected.append({"target_field": name, "reason": "FIELD_NOT_DESCRIPTIVE"})
            else:
                allowed.append(name)
        if not allowed:
            return []
        facts_text = "\n".join(f"{key}: {value}" for key, value in sorted(confirmed_facts.items()))
        response = self._provider.generate_structured(
            prompt=_PROMPT,
            schema_name=SCHEMA_NAME,
            payload={"fields": allowed, "facts": wrap_untrusted(facts_text, source="confirmed_facts")},
        )
        return self._to_candidates(response, allowed, processing_job_id, product_id)

    def _to_candidates(
        self, response: dict[str, Any], allowed: list[str], processing_job_id: UUID, product_id: UUID
    ) -> list[dict[str, Any]]:
        """Фильтрует ответ модели: только запрошенные поля, строки и без запрещённого содержимого."""
        candidates: list[dict[str, Any]] = []
        for name, raw in response.items():
            if name not in allowed:
                self.last_rejected.append({"target_field": name, "reason": "FIELD_NOT_REQUESTED"})
                continue
            if not isinstance(raw, str) or not raw.strip():
                self.last_rejected.append({"target_field": name, "reason": "VALUE_NOT_TEXT"})
                continue
            value = sanitize_excerpt(raw, max_chars=2000)
            reason = _forbidden_value(value)
            if reason:
                self.last_rejected.append({"target_field": name, "reason": reason})
                continue
            candidates.append(
                {
                    "id": uuid4(),
                    "processing_job_id": processing_job_id,
                    "target_field": name,
                    "association_status": AssociationStatus.CANDIDATE,
                    "source_type": EvidenceSourceType.AI_GENERATED,
                    "raw_value": value,
                    "normalized_candidate": value,
                    "extraction_route": None,
                    "linked_entity_id": product_id,
                }
            )
        return candidates
