"""Типизированные входные/выходные контракты агентов конвейера."""

from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.domain import (
    FieldEvidenceContract,
    ProductCardVersionContract,
    ProductComponentContract,
    ProductContract,
    ProductVariantContract,
)
from app.schemas.enums import EnrichmentMode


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
    # Привязка id evidence → source_locator блока-источника (в FieldEvidenceContract локатора нет)
    evidence_locators: dict[str, str] = Field(default_factory=dict)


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
    # Происхождение факта (SOURCE_DOCUMENT / EXTERNAL_WEB / USER_INPUT) для бейджей Field Origin
    fact_origins: dict[str, str] = Field(default_factory=dict)
    task_instructions: str | None = None


class CardContentResult(AgentModel):
    """Ограниченный текстовый результат генерации карточки."""

    card: ProductCardVersionContract
    generated_fields: list[str] = Field(default_factory=list)


class AgentRunLimits(AgentModel):
    """Жёсткие лимиты одного запуска оркестратора (по умолчанию как в `Settings`)."""

    max_steps: int = Field(default=20, ge=1)
    max_model_calls: int = Field(default=30, ge=0)
    max_tool_calls: int = Field(default=50, ge=0)


class AgentToolSpec(AgentModel):
    """Описание инструмента в реестре оркестратора; `kind` определяет, какой счётчик расходуется."""

    name: str = Field(min_length=1)
    kind: Literal["tool", "model"] = "tool"
    description: str = ""


class AgentRunReport(AgentModel):
    """Отчёт запуска: счётчики, результаты шагов и ошибки."""

    steps: int = 0
    model_calls: int = 0
    tool_calls: int = 0
    completed: bool = False
    results: dict[str, Any] = Field(default_factory=dict)
    errors: list[dict[str, Any]] = Field(default_factory=list)
    trace: list[dict[str, Any]] = Field(default_factory=list)


class EnrichmentInput(AgentModel):
    """Вход безопасного обогащения товара."""

    processing_job_id: UUID
    product_id: UUID
    query_terms: list[str] = Field(default_factory=list)
    known_facts: dict[str, Any] = Field(default_factory=dict)
    target_fields: list[str] = Field(default_factory=list)
    mode: EnrichmentMode = EnrichmentMode.OFF


class EnrichmentResult(AgentModel):
    """Кандидаты evidence из внешних источников и отклонённые значения."""

    candidates: list[dict[str, Any]] = Field(default_factory=list)
    rejected: list[dict[str, Any]] = Field(default_factory=list)
    skipped_reason: str | None = None


class MediaPreparationInput(AgentModel):
    """Вход подготовки медиа: элементы с `id`, `content_sha256`, `width`, `height`."""

    processing_job_id: UUID
    items: list[dict[str, Any]] = Field(default_factory=list)


class MediaPreparationResult(AgentModel):
    """Результат подготовки медиа: уникальные элементы, дубликаты и план производных."""

    unique: list[dict[str, Any]] = Field(default_factory=list)
    duplicates: dict[str, str] = Field(default_factory=dict)
    derivatives: list[dict[str, Any]] = Field(default_factory=list)


class ProductMatchResult(AgentModel):
    """Кандидаты дедупликации товаров (статус всегда OPEN до решения человека)."""

    processing_job_id: UUID
    proposals: list[dict[str, Any]] = Field(default_factory=list)
