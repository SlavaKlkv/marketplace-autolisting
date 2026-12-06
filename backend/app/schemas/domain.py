"""Pydantic-контракты доменных сущностей и инварианты версионности."""

from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.schemas.enums import (
    ApprovalStatus,
    AssociationStatus,
    AssortmentPriceSegment,
    ClarificationStatus,
    EvidenceSourceType,
    ExtractionRoute,
    MatchCandidateStatus,
    ModerationStatus,
    OutboxStatus,
    PriceSubmissionStatus,
    ProcessingOutcome,
    ProductEntityRole,
    PublicationStatus,
    ScanStatus,
    SourceCatalogDirection,
    SourceCatalogSubgroup,
    StageRunStatus,
    SupportedLocale,
    WorkflowStatus,
)


class StrictModel(BaseModel):
    """Базовая строгая модель без лишних полей."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class ProductContract(StrictModel):
    """Контракт внутренней товарной сущности."""

    id: UUID = Field(default_factory=uuid4)
    processing_job_id: UUID
    entity_role: ProductEntityRole
    manufacturer_model_code: str | None = None
    brand_name: str | None = None
    manufacturer_name: str | None = None
    title_raw: str | None = None
    title_normalized: str | None = None
    source_product_code: str | None = None
    gtin: str | None = None
    source_price_amount: Decimal | None = None
    source_price_currency: str | None = None
    source_catalog_direction: SourceCatalogDirection | None = None
    source_catalog_subgroup: SourceCatalogSubgroup | None = None
    assortment_price_segment: AssortmentPriceSegment | None = None
    attributes: dict[str, Any] = Field(default_factory=dict)
    source_metadata_raw: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_sellable_identifiers(self) -> ProductContract:
        """GTIN и source_product_code допустимы на Product только для продаваемой роли."""
        if self.entity_role == ProductEntityRole.MODEL and (self.gtin or self.source_product_code):
            raise ValueError(
                "Для роли MODEL идентификаторы позиции и GTIN хранятся на ProductVariant",
            )
        return self


class ProductVariantContract(StrictModel):
    """Контракт продаваемого варианта модели."""

    id: UUID = Field(default_factory=uuid4)
    product_id: UUID
    source_product_code: str | None = None
    gtin: str | None = None
    title_raw: str | None = None
    source_price_amount: Decimal | None = None
    source_price_currency: str | None = None
    price_qualifier: str | None = None
    price_basis: str | None = None
    attributes: dict[str, Any] = Field(default_factory=dict)


class ProductComponentContract(StrictModel):
    """Контракт связи комплекта с компонентом."""

    id: UUID = Field(default_factory=uuid4)
    parent_product_id: UUID
    component_product_id: UUID | None = None
    component_variant_id: UUID | None = None
    relation_type: str
    quantity: Decimal | None = None


class ProductCardVersionContract(StrictModel):
    """Инвариант версионности карточки: card_id + version + fingerprint."""

    card_id: UUID
    version: int = Field(ge=1)
    fingerprint: str = Field(min_length=8, max_length=128)
    approval_status: ApprovalStatus = ApprovalStatus.PENDING
    publication_status: PublicationStatus = PublicationStatus.NOT_REQUESTED
    price_submission_status: PriceSubmissionStatus = PriceSubmissionStatus.NOT_REQUESTED
    moderation_status: ModerationStatus = ModerationStatus.NOT_APPLICABLE
    payload: dict[str, Any] = Field(default_factory=dict)

    @field_validator("fingerprint")
    @classmethod
    def fingerprint_not_blank(cls, value: str) -> str:
        """Запрещает пустой fingerprint."""
        if not value.strip():
            raise ValueError("fingerprint обязателен")
        return value.strip()

    def with_user_edit(self, *, new_fingerprint: str) -> ProductCardVersionContract:
        """Любая принятая правка создаёт новую версию со статусом PENDING."""
        return self.model_copy(
            update={
                "version": self.version + 1,
                "fingerprint": new_fingerprint,
                "approval_status": ApprovalStatus.PENDING,
            }
        )


class ProductCardReviewContract(StrictModel):
    """Согласование привязано к конкретной версии и fingerprint."""

    card_id: UUID
    version: int = Field(ge=1)
    fingerprint: str
    approval_status: ApprovalStatus

    def assert_matches_card(self, card: ProductCardVersionContract) -> None:
        """Блокирует устаревшее подтверждение при расхождении версии/fingerprint."""
        if self.card_id != card.card_id or self.version != card.version or self.fingerprint != card.fingerprint:
            raise ValueError("Устаревшее согласование: версия или fingerprint не совпадают")


class ProcessingJobContract(StrictModel):
    """Контракт задачи с независимыми статусами обработки и workflow."""

    id: UUID = Field(default_factory=uuid4)
    workflow_status: WorkflowStatus = WorkflowStatus.DRAFT
    processing_outcome: ProcessingOutcome = ProcessingOutcome.IN_PROGRESS
    telegram_update_id: int | None = None
    task_description: str | None = None
    task_instructions: str | None = None
    max_ai_budget: Decimal = Field(default=Decimal("5.0"), ge=0)
    ai_budget_currency: str = "USD"
    enrichment_settings_snapshot: dict[str, Any] = Field(default_factory=dict)


class FieldEvidenceContract(StrictModel):
    """Контракт неизменяемого доказательства поля."""

    id: UUID = Field(default_factory=uuid4)
    processing_job_id: UUID
    target_field: str
    association_status: AssociationStatus = AssociationStatus.UNLINKED
    source_type: EvidenceSourceType = EvidenceSourceType.SOURCE_DOCUMENT
    raw_value: str | None = None
    normalized_candidate: str | None = None
    extraction_route: ExtractionRoute | None = None
    linked_entity_id: UUID | None = None


class SourceDocumentContract(StrictModel):
    """Контракт исходного документа и quarantine-метаданных."""

    id: UUID = Field(default_factory=uuid4)
    processing_job_id: UUID
    original_filename: str
    content_sha256: str = Field(min_length=64, max_length=64)
    storage_key: str
    version: int = Field(default=1, ge=1)
    scan_status: ScanStatus = ScanStatus.PENDING
    object_version_id: str | None = None
    verified_object_version_id: str | None = None

    @model_validator(mode="after")
    def verified_only_when_clean(self) -> SourceDocumentContract:
        """Verified VersionId допустим только после CLEAN."""
        if self.verified_object_version_id and self.scan_status != ScanStatus.CLEAN:
            raise ValueError("verified_object_version_id допускается только при scan_status=CLEAN")
        return self


class OutboxEventContract(StrictModel):
    """Контракт события outbox с ключом идемпотентности."""

    id: UUID = Field(default_factory=uuid4)
    event_type: str
    idempotency_key: str = Field(min_length=1)
    queue_name: str
    status: OutboxStatus = OutboxStatus.PENDING
    payload: dict[str, Any] = Field(default_factory=dict)


class ProcessingStageRunContract(StrictModel):
    """Контракт попытки этапа обработки."""

    id: UUID = Field(default_factory=uuid4)
    processing_job_id: UUID
    stage_name: str
    status: StageRunStatus = StageRunStatus.PENDING
    attempt: int = Field(default=1, ge=1)
    checkpoint: dict[str, Any] = Field(default_factory=dict)
    input_fingerprint: str | None = None
    cache_hit: bool = False


class UserClarificationContract(StrictModel):
    """Контракт уточнения с идемпотентным question_id."""

    question_id: str
    processing_job_id: UUID
    scope_type: str
    question_text: str
    question_version: int = Field(default=1, ge=1)
    status: ClarificationStatus = ClarificationStatus.OPEN
    is_blocking: bool = True


class MatchCandidateContract(StrictModel):
    """Контракт кандидата дедупликации."""

    id: UUID = Field(default_factory=uuid4)
    processing_job_id: UUID
    left_entity_type: str
    left_entity_id: UUID
    right_entity_type: str
    right_entity_id: UUID
    status: MatchCandidateStatus = MatchCandidateStatus.OPEN


class CatalogProfileContract(StrictModel):
    """Контракт версионируемого профиля каталога."""

    code: str
    version: str
    fingerprint: str
    title: str
    config: dict[str, Any] = Field(default_factory=dict)


class LocaleContentContract(StrictModel):
    """Локализованный фрагмент с меткой оригинала."""

    locale: SupportedLocale
    title: str | None = None
    description: str | None = None
    is_original: bool = False
    original_language: str | None = None


class StatusIndependenceContract(StrictModel):
    """Явная независимость статусов обработки, согласования и маркетплейса."""

    processing_outcome: ProcessingOutcome
    approval_status: ApprovalStatus
    publication_status: PublicationStatus
    price_submission_status: PriceSubmissionStatus
    moderation_status: ModerationStatus

    @model_validator(mode="after")
    def ensure_independent_axes(self) -> StatusIndependenceContract:
        """Проверяет, что оси статусов заданы явно и не подменяют друг друга."""
        # Сам факт раздельных полей — инвариант; дополнительно запрещаем «схлопывание»
        # через одинаковые смысловые ярлыки на разных осях при FAILED обработки.
        if self.processing_outcome == ProcessingOutcome.FAILED and self.approval_status == ApprovalStatus.APPROVED:
            raise ValueError("FAILED processing_outcome несовместим с APPROVED approval_status")
        return self


class PriceConversionContract(StrictModel):
    """Снимок курса валют на задачу."""

    processing_job_id: UUID
    from_currency: str = Field(min_length=3, max_length=3)
    to_currency: str = Field(min_length=3, max_length=3)
    rate: Decimal = Field(gt=0)
    rate_timestamp: datetime | None = None
    snapshot_fingerprint: str
