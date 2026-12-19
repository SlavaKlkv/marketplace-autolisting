"""ORM-модели конвейера обработки документов и прослеживаемости."""

from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import DateTime, ForeignKey, Integer, Numeric, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class ProcessingJob(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Задача обработки входных материалов пользователя."""

    __tablename__ = "processing_jobs"
    __table_args__ = (UniqueConstraint("telegram_update_id", name="uq_processing_jobs_telegram_update_id"),)

    external_user_id: Mapped[str | None] = mapped_column(String(128), index=True)
    channel: Mapped[str] = mapped_column(String(32), default="telegram", nullable=False)
    task_description: Mapped[str | None] = mapped_column(Text)
    task_instructions: Mapped[str | None] = mapped_column(Text)
    workflow_status: Mapped[str] = mapped_column(String(64), nullable=False, default="DRAFT")
    processing_outcome: Mapped[str] = mapped_column(String(64), nullable=False, default="IN_PROGRESS")
    telegram_update_id: Mapped[int | None] = mapped_column(Integer)
    current_clarification_id: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True))
    content_profile_id: Mapped[str | None] = mapped_column(String(128))
    content_profile_version: Mapped[str | None] = mapped_column(String(64))
    content_profile_fingerprint: Mapped[str | None] = mapped_column(String(128))
    max_ai_budget: Mapped[Decimal] = mapped_column(Numeric(12, 4), nullable=False, default=Decimal("5.0"))
    ai_budget_currency: Mapped[str] = mapped_column(String(3), nullable=False, default="USD")
    enrichment_settings_snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    settings_snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    error_summary: Mapped[str | None] = mapped_column(Text)
    # Момент логического архива: задача скрыта из основного списка, но её данные доступны.
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)

    documents: Mapped[list[SourceDocument]] = relationship(back_populates="processing_job")


class SourceDocument(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Исходный файл или текстовый источник в рамках задачи."""

    __tablename__ = "source_documents"
    __table_args__ = (
        UniqueConstraint("processing_job_id", "content_sha256", "version", name="uq_source_doc_job_sha_version"),
    )

    processing_job_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("processing_jobs.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    original_filename: Mapped[str] = mapped_column(String(512), nullable=False)
    declared_mime_type: Mapped[str | None] = mapped_column(String(255))
    detected_mime_type: Mapped[str | None] = mapped_column(String(255))
    source_format: Mapped[str | None] = mapped_column(String(32))
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    content_sha256: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    storage_key: Mapped[str] = mapped_column(String(1024), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    upload_session_id: Mapped[str | None] = mapped_column(String(128), index=True)
    object_version_id: Mapped[str | None] = mapped_column(String(255))
    verified_object_version_id: Mapped[str | None] = mapped_column(String(255))
    checksum_algorithm: Mapped[str | None] = mapped_column(String(32))
    checksum_value: Mapped[str | None] = mapped_column(String(128))
    scan_status: Mapped[str] = mapped_column(String(64), nullable=False, default="PENDING")
    scan_completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    declared_source_role: Mapped[str | None] = mapped_column(String(64))
    detected_source_role: Mapped[str | None] = mapped_column(String(64))
    source_role: Mapped[str | None] = mapped_column(String(64))
    source_role_confidence: Mapped[Decimal | None] = mapped_column(Numeric(5, 4))
    source_language: Mapped[str | None] = mapped_column(String(16))
    source_catalog_direction: Mapped[str | None] = mapped_column(String(64))
    source_catalog_subgroup: Mapped[str | None] = mapped_column(String(64))
    assortment_price_segment: Mapped[str | None] = mapped_column(String(64))
    previous_document_id: Mapped[UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("source_documents.id", ondelete="SET NULL"),
    )
    source_metadata_raw: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)

    processing_job: Mapped[ProcessingJob] = relationship(back_populates="documents")
    pages: Mapped[list[DocumentPage]] = relationship(back_populates="source_document")
    blocks: Mapped[list[DocumentBlock]] = relationship(back_populates="source_document")


class DocumentPage(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Страница PDF/TIFF/изображение или слайд PPTX."""

    __tablename__ = "document_pages"
    __table_args__ = (UniqueConstraint("source_document_id", "page_number", name="uq_document_pages_doc_page"),)

    source_document_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("source_documents.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    page_number: Mapped[int] = mapped_column(Integer, nullable=False)
    source_locator: Mapped[str] = mapped_column(String(255), nullable=False)
    page_role: Mapped[str | None] = mapped_column(String(64))
    layout_type: Mapped[str | None] = mapped_column(String(64))
    processing_status: Mapped[str] = mapped_column(String(64), nullable=False, default="PENDING")
    page_content_fingerprint: Mapped[str | None] = mapped_column(String(128), index=True)
    text_content_fingerprint: Mapped[str | None] = mapped_column(String(128))
    rendered_content_fingerprint: Mapped[str | None] = mapped_column(String(128))
    rendered_storage_key: Mapped[str | None] = mapped_column(String(1024))
    ocr_payload: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)

    source_document: Mapped[SourceDocument] = relationship(back_populates="pages")
    blocks: Mapped[list[DocumentBlock]] = relationship(back_populates="page")


class DocumentBlock(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Нормализованный блок содержимого документа с локатором источника."""

    __tablename__ = "document_blocks"

    source_document_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("source_documents.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    page_id: Mapped[UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("document_pages.id", ondelete="SET NULL"),
        index=True,
    )
    block_family: Mapped[str] = mapped_column(String(64), nullable=False)
    block_type: Mapped[str] = mapped_column(String(64), nullable=False)
    source_locator: Mapped[str] = mapped_column(String(512), nullable=False)
    reading_order: Mapped[int | None] = mapped_column(Integer)
    bbox: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    raw_content: Mapped[str | None] = mapped_column(Text)
    normalized_content: Mapped[str | None] = mapped_column(Text)
    extraction_route: Mapped[str | None] = mapped_column(String(32))
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)

    source_document: Mapped[SourceDocument] = relationship(back_populates="blocks")
    page: Mapped[DocumentPage | None] = relationship(back_populates="blocks")


class DocumentBlockRelation(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Отношение между блоками документа или cross-document reference."""

    __tablename__ = "document_block_relations"

    from_block_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("document_blocks.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    to_block_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("document_blocks.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    relation_type: Mapped[str] = mapped_column(String(64), nullable=False)
    confidence: Mapped[Decimal | None] = mapped_column(Numeric(5, 4))
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)


class FieldEvidence(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Неизменяемое доказательство/кандидат значения поля."""

    __tablename__ = "field_evidence"

    processing_job_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("processing_jobs.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    source_document_id: Mapped[UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("source_documents.id", ondelete="SET NULL"),
    )
    document_block_id: Mapped[UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("document_blocks.id", ondelete="SET NULL"),
    )
    page_id: Mapped[UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("document_pages.id", ondelete="SET NULL"),
    )
    processing_stage_run_id: Mapped[UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("processing_stage_runs.id", ondelete="SET NULL"),
    )
    linked_entity_type: Mapped[str | None] = mapped_column(String(64))
    linked_entity_id: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True), index=True)
    candidate_type: Mapped[str | None] = mapped_column(String(64))
    target_field: Mapped[str] = mapped_column(String(128), nullable=False)
    association_status: Mapped[str] = mapped_column(String(32), nullable=False, default="UNLINKED")
    source_type: Mapped[str] = mapped_column(String(32), nullable=False, default="SOURCE_DOCUMENT")
    raw_value: Mapped[str | None] = mapped_column(Text)
    source_language: Mapped[str | None] = mapped_column(String(16))
    normalized_candidate: Mapped[str | None] = mapped_column(Text)
    source_locator: Mapped[str | None] = mapped_column(String(512))
    bbox: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    extraction_method: Mapped[str | None] = mapped_column(String(64))
    extraction_route: Mapped[str | None] = mapped_column(String(32))
    model_provider: Mapped[str | None] = mapped_column(String(64))
    model_id: Mapped[str | None] = mapped_column(String(128))
    prompt_version: Mapped[str | None] = mapped_column(String(64))
    config_version: Mapped[str | None] = mapped_column(String(64))
    ocr_confidence: Mapped[Decimal | None] = mapped_column(Numeric(5, 4))
    extraction_confidence: Mapped[Decimal | None] = mapped_column(Numeric(5, 4))
    deterministic_check_result: Mapped[str | None] = mapped_column(String(64))
    content_sha256: Mapped[str | None] = mapped_column(String(64))
    canonical_url: Mapped[str | None] = mapped_column(String(2048))
    page_title: Mapped[str | None] = mapped_column(String(512))
    publisher_domain: Mapped[str | None] = mapped_column(String(255))
    retrieved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    fragment_checksum: Mapped[str | None] = mapped_column(String(128))
    match_confidence: Mapped[Decimal | None] = mapped_column(Numeric(5, 4))
    search_fingerprint: Mapped[str | None] = mapped_column(String(128))
    extra: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)


class PriceObservation(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Наблюдение цены с подтверждённым scope привязки."""

    __tablename__ = "price_observations"

    processing_job_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("processing_jobs.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    source_document_id: Mapped[UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("source_documents.id", ondelete="SET NULL"),
    )
    document_block_id: Mapped[UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("document_blocks.id", ondelete="SET NULL"),
    )
    linked_product_id: Mapped[UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("products.id", ondelete="SET NULL"),
    )
    linked_variant_id: Mapped[UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("product_variants.id", ondelete="SET NULL"),
    )
    amount: Mapped[Decimal | None] = mapped_column(Numeric(18, 6))
    currency_code: Mapped[str | None] = mapped_column(String(3))
    price_qualifier: Mapped[str | None] = mapped_column(String(64))
    price_basis: Mapped[str | None] = mapped_column(String(64))
    scope_confirmed: Mapped[bool] = mapped_column(default=False, nullable=False)
    raw_text: Mapped[str | None] = mapped_column(Text)
    source_locator: Mapped[str | None] = mapped_column(String(512))
    evidence_id: Mapped[UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("field_evidence.id", ondelete="SET NULL"),
    )


class ProductMedia(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Медиафайл, связанный с товаром или вариантом."""

    __tablename__ = "product_media"

    processing_job_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("processing_jobs.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    product_id: Mapped[UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("products.id", ondelete="SET NULL"),
    )
    variant_id: Mapped[UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("product_variants.id", ondelete="SET NULL"),
    )
    source_document_id: Mapped[UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("source_documents.id", ondelete="SET NULL"),
    )
    storage_key: Mapped[str] = mapped_column(String(1024), nullable=False)
    content_sha256: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    mime_type: Mapped[str | None] = mapped_column(String(255))
    width: Mapped[int | None] = mapped_column(Integer)
    height: Mapped[int | None] = mapped_column(Integer)
    is_exact_duplicate: Mapped[bool] = mapped_column(default=False, nullable=False)
    derived_from_media_id: Mapped[UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("product_media.id", ondelete="SET NULL"),
    )
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)


class ProductMatchCandidate(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Кандидат безопасной дедупликации Product/ProductVariant."""

    __tablename__ = "product_match_candidates"

    processing_job_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("processing_jobs.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    left_entity_type: Mapped[str] = mapped_column(String(32), nullable=False)
    left_entity_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    right_entity_type: Mapped[str] = mapped_column(String(32), nullable=False)
    right_entity_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="OPEN")
    score: Mapped[Decimal | None] = mapped_column(Numeric(5, 4))
    rationale: Mapped[str | None] = mapped_column(Text)
    scope_fingerprint: Mapped[str | None] = mapped_column(String(128))


class CatalogProfile(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Версионируемый профиль интерпретации каталога (YAML/JSON)."""

    __tablename__ = "catalog_profiles"
    __table_args__ = (UniqueConstraint("code", "version", name="uq_catalog_profiles_code_version"),)

    code: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    version: Mapped[str] = mapped_column(String(64), nullable=False)
    fingerprint: Mapped[str] = mapped_column(String(128), nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    config: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    is_active: Mapped[bool] = mapped_column(default=True, nullable=False)


class CatalogProfileAssignment(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Назначение CatalogProfile на документ/раздел/страницы задачи."""

    __tablename__ = "catalog_profile_assignments"

    processing_job_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("processing_jobs.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    catalog_profile_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("catalog_profiles.id", ondelete="RESTRICT"),
        nullable=False,
    )
    profile_code: Mapped[str] = mapped_column(String(128), nullable=False)
    profile_version: Mapped[str] = mapped_column(String(64), nullable=False)
    profile_fingerprint: Mapped[str] = mapped_column(String(128), nullable=False)
    scope_type: Mapped[str] = mapped_column(String(32), nullable=False)
    source_document_id: Mapped[UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("source_documents.id", ondelete="CASCADE"),
    )
    page_id: Mapped[UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("document_pages.id", ondelete="CASCADE"),
    )
    page_from: Mapped[int | None] = mapped_column(Integer)
    page_to: Mapped[int | None] = mapped_column(Integer)
