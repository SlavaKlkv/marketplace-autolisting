"""Типизированные входные/выходные контракты агентов конвейера."""

from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.domain import (
    FieldEvidenceContract,
    ProductCardVersionContract,
    ProductComponentContract,
    ProductContract,
    ProductVariantContract,
)


class AgentModel(BaseModel):
    """Базовый контракт агента."""

    model_config = ConfigDict(extra="forbid")


class CatalogExtractionInput(AgentModel):
    """Вход Catalog Extraction Agent."""

    processing_job_id: UUID
    source_document_ids: list[UUID]
    catalog_profile_fingerprint: str | None = None


class CatalogExtractionResult(AgentModel):
    """Выход Catalog Extraction Agent: блоки и evidence без молчаливого схлопывания."""

    processing_job_id: UUID
    evidence: list[FieldEvidenceContract] = Field(default_factory=list)
    issues: list[dict[str, Any]] = Field(default_factory=list)


class ProductStructuringInput(AgentModel):
    """Вход Product Structuring Agent."""

    processing_job_id: UUID
    evidence_ids: list[UUID] = Field(default_factory=list)


class ProductStructuringResult(AgentModel):
    """Выход структурирования товаров, вариантов и комплектов."""

    products: list[ProductContract] = Field(default_factory=list)
    variants: list[ProductVariantContract] = Field(default_factory=list)
    components: list[ProductComponentContract] = Field(default_factory=list)
    unresolved_conflicts: list[dict[str, Any]] = Field(default_factory=list)


class CardContentInput(AgentModel):
    """Вход Card Content Agent: только подтверждённые факты."""

    processing_job_id: UUID
    product_id: UUID
    variant_id: UUID | None = None
    confirmed_facts: dict[str, Any] = Field(default_factory=dict)


class CardContentResult(AgentModel):
    """Ограниченный текстовый результат генерации карточки."""

    card: ProductCardVersionContract
    generated_fields: list[str] = Field(default_factory=list)
