"""ORM-модели надёжности, кешей, outbox, экспорта и учёта AI."""

from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import DateTime, ForeignKey, Integer, Numeric, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class ProcessingStageRun(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Попытка/checkpoint отдельного этапа обработки."""

    __tablename__ = "processing_stage_runs"

    processing_job_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("processing_jobs.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    source_document_id: Mapped[UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("source_documents.id", ondelete="CASCADE"),
    )
    page_id: Mapped[UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("document_pages.id", ondelete="CASCADE"),
    )
    stage_name: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="PENDING")
    attempt: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    checkpoint: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    input_fingerprint: Mapped[str | None] = mapped_column(String(128), index=True)
    output_fingerprint: Mapped[str | None] = mapped_column(String(128))
    cache_hit: Mapped[bool] = mapped_column(default=False, nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error_code: Mapped[str | None] = mapped_column(String(64))
    error_message: Mapped[str | None] = mapped_column(Text)


class ProcessingIssue(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Изолированная ошибка страницы/листа/блока без остановки независимых областей."""

    __tablename__ = "processing_issues"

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
    page_id: Mapped[UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("document_pages.id", ondelete="SET NULL"),
    )
    document_block_id: Mapped[UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("document_blocks.id", ondelete="SET NULL"),
    )
    stage_run_id: Mapped[UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("processing_stage_runs.id", ondelete="SET NULL"),
    )
    scope_type: Mapped[str] = mapped_column(String(32), nullable=False)
    severity: Mapped[str] = mapped_column(String(32), nullable=False, default="ERROR")
    code: Mapped[str] = mapped_column(String(64), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    retryable: Mapped[bool] = mapped_column(default=False, nullable=False)
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)


class AIUsageRecord(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Учёт и резервирование бюджета AI по задаче."""

    __tablename__ = "ai_usage_records"

    processing_job_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("processing_jobs.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    stage_run_id: Mapped[UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("processing_stage_runs.id", ondelete="SET NULL"),
    )
    provider: Mapped[str] = mapped_column(String(64), nullable=False)
    model_id: Mapped[str] = mapped_column(String(128), nullable=False)
    operation: Mapped[str] = mapped_column(String(64), nullable=False)
    reserved_amount: Mapped[Decimal] = mapped_column(Numeric(12, 6), nullable=False, default=Decimal("0"))
    actual_amount: Mapped[Decimal | None] = mapped_column(Numeric(12, 6))
    estimated_amount: Mapped[Decimal | None] = mapped_column(Numeric(12, 6))
    currency_code: Mapped[str] = mapped_column(String(3), nullable=False, default="USD")
    cost_status: Mapped[str] = mapped_column(String(32), nullable=False, default="reserved")
    input_tokens: Mapped[int | None] = mapped_column(Integer)
    output_tokens: Mapped[int | None] = mapped_column(Integer)
    request_fingerprint: Mapped[str | None] = mapped_column(String(128), index=True)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)


class OCRCacheEntry(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Кеш результатов OCR/layout по fingerprint содержимого."""

    __tablename__ = "ocr_cache_entries"
    __table_args__ = (UniqueConstraint("cache_key", name="uq_ocr_cache_key"),)

    cache_key: Mapped[str] = mapped_column(String(128), nullable=False)
    page_content_fingerprint: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    engine: Mapped[str] = mapped_column(String(64), nullable=False)
    engine_version: Mapped[str | None] = mapped_column(String(64))
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AIResultCacheEntry(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Кеш AI-результатов с проверкой области доступа и валидности."""

    __tablename__ = "ai_result_cache_entries"
    __table_args__ = (UniqueConstraint("cache_key", name="uq_ai_result_cache_key"),)

    cache_key: Mapped[str] = mapped_column(String(128), nullable=False)
    processing_job_id: Mapped[UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("processing_jobs.id", ondelete="CASCADE"),
        index=True,
    )
    access_scope: Mapped[str] = mapped_column(String(128), nullable=False)
    model_id: Mapped[str] = mapped_column(String(128), nullable=False)
    prompt_fingerprint: Mapped[str] = mapped_column(String(128), nullable=False)
    input_fingerprint: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    is_valid: Mapped[bool] = mapped_column(default=True, nullable=False)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ProcessingQualityReport(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Сводный отчёт качества обработки задачи."""

    __tablename__ = "processing_quality_reports"
    __table_args__ = (UniqueConstraint("processing_job_id", name="uq_quality_report_job"),)

    processing_job_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("processing_jobs.id", ondelete="CASCADE"),
        nullable=False,
    )
    metrics: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    ai_cost_actual: Mapped[Decimal | None] = mapped_column(Numeric(12, 6))
    ai_cost_estimated: Mapped[Decimal | None] = mapped_column(Numeric(12, 6))
    ai_cost_unknown: Mapped[bool] = mapped_column(default=False, nullable=False)
    ai_cost_currency: Mapped[str] = mapped_column(String(3), nullable=False, default="USD")
    approved_cards_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class OutboxEvent(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Событие Transactional Outbox для публикации в RabbitMQ."""

    __tablename__ = "outbox_events"
    __table_args__ = (UniqueConstraint("idempotency_key", name="uq_outbox_idempotency_key"),)

    processing_job_id: Mapped[UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("processing_jobs.id", ondelete="SET NULL"),
        index=True,
    )
    event_type: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(255), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="PENDING", index=True)
    queue_name: Mapped[str] = mapped_column(String(128), nullable=False)
    attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    next_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    leased_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    leased_by: Mapped[str | None] = mapped_column(String(128))
    last_error: Mapped[str | None] = mapped_column(Text)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ExportArtifact(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Сохранённый артефакт универсального экспорта JSON/CSV."""

    __tablename__ = "export_artifacts"

    processing_job_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("processing_jobs.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    template_code: Mapped[str] = mapped_column(String(128), nullable=False, default="universal")
    template_version: Mapped[str | None] = mapped_column(String(64))
    template_fingerprint: Mapped[str | None] = mapped_column(String(128))
    format: Mapped[str] = mapped_column(String(16), nullable=False)
    storage_key: Mapped[str] = mapped_column(String(1024), nullable=False)
    content_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    locale: Mapped[str | None] = mapped_column(String(16))
    currency_code: Mapped[str | None] = mapped_column(String(3))
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)


class MarketplacePublication(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Запись создания/обновления внешней товарной карточки через MarketplaceAdapter."""

    __tablename__ = "marketplace_publications"
    __table_args__ = (UniqueConstraint("idempotency_key", name="uq_marketplace_publication_idempotency"),)

    processing_job_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("processing_jobs.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    product_card_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("product_cards.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    product_card_version: Mapped[int] = mapped_column(Integer, nullable=False)
    adapter_key: Mapped[str] = mapped_column(String(64), nullable=False, default="woocommerce")
    marketplace_id: Mapped[str] = mapped_column(String(64), nullable=False, default="WOOCOMMERCE")
    external_category_id: Mapped[str | None] = mapped_column(String(128))
    mapping_version: Mapped[str | None] = mapped_column(String(64))
    external_item_id: Mapped[str | None] = mapped_column(String(128))
    external_offer_id: Mapped[str | None] = mapped_column(String(128))
    external_listing_id: Mapped[str | None] = mapped_column(String(128))
    idempotency_key: Mapped[str] = mapped_column(String(255), nullable=False)
    approved_fingerprint: Mapped[str] = mapped_column(String(128), nullable=False)
    publication_status: Mapped[str] = mapped_column(String(32), nullable=False, default="NOT_SUBMITTED")
    compliance_status: Mapped[str] = mapped_column(String(32), nullable=False, default="NOT_CHECKED")
    payload_checksum: Mapped[str | None] = mapped_column(String(64))
    media_manifest: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list, nullable=False)
    adapter_metadata: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    request_payload: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    response_payload: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    error_details: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    leased_by: Mapped[str | None] = mapped_column(String(128))


class ContentProfile(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Версионируемый набор правил формирования текстового контента карточки."""

    __tablename__ = "content_profiles"
    __table_args__ = (UniqueConstraint("code", "version", name="uq_content_profiles_code_version"),)

    code: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    version: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="ACTIVE")
    category_code: Mapped[str | None] = mapped_column(String(128))
    locale: Mapped[str | None] = mapped_column(String(16))
    config: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    fingerprint: Mapped[str] = mapped_column(String(128), nullable=False)


class MarketplaceListingMapping(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Версионируемая конфигурация преобразования ProductCard в payload целевой площадки."""

    __tablename__ = "marketplace_listing_mappings"
    __table_args__ = (UniqueConstraint("code", "version", name="uq_marketplace_listing_mappings_code_version"),)

    code: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    version: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="ACTIVE")
    adapter_key: Mapped[str] = mapped_column(String(64), nullable=False)
    marketplace_id: Mapped[str] = mapped_column(String(64), nullable=False)
    external_category_id: Mapped[str | None] = mapped_column(String(128))
    config: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    fingerprint: Mapped[str] = mapped_column(String(128), nullable=False)
