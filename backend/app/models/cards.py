"""ORM-модели версионирования карточек, согласования и уточнений."""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class ProductCard(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Версионируемая универсальная товарная карточка."""

    __tablename__ = "product_cards"
    __table_args__ = (UniqueConstraint("card_id", "version", name="uq_product_cards_card_version"),)

    card_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False, index=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    fingerprint: Mapped[str] = mapped_column(String(128), nullable=False)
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
    approval_status: Mapped[str] = mapped_column(String(32), nullable=False, default="PENDING")
    publication_status: Mapped[str] = mapped_column(String(32), nullable=False, default="NOT_REQUESTED")
    price_submission_status: Mapped[str] = mapped_column(String(32), nullable=False, default="NOT_REQUESTED")
    moderation_status: Mapped[str] = mapped_column(String(32), nullable=False, default="NOT_APPLICABLE")
    category_code: Mapped[str | None] = mapped_column(String(128))
    category_path: Mapped[str | None] = mapped_column(String(512))
    source_catalog_direction: Mapped[str | None] = mapped_column(String(64))
    source_catalog_subgroup: Mapped[str | None] = mapped_column(String(64))
    assortment_price_segment: Mapped[str | None] = mapped_column(String(64))
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    source_metadata_raw: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    is_latest: Mapped[bool] = mapped_column(default=True, nullable=False)

    locales: Mapped[list[ProductCardLocale]] = relationship(back_populates="product_card")
    reviews: Mapped[list[ProductCardReview]] = relationship(back_populates="product_card")


class ProductCardLocale(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Локализованный текст карточки с сохранением оригинала."""

    __tablename__ = "product_card_locales"
    __table_args__ = (UniqueConstraint("product_card_id", "locale", name="uq_card_locale"),)

    product_card_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("product_cards.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    locale: Mapped[str] = mapped_column(String(16), nullable=False)
    title: Mapped[str | None] = mapped_column(Text)
    description: Mapped[str | None] = mapped_column(Text)
    original_title: Mapped[str | None] = mapped_column(Text)
    original_description: Mapped[str | None] = mapped_column(Text)
    original_language: Mapped[str | None] = mapped_column(String(16))
    is_original: Mapped[bool] = mapped_column(default=False, nullable=False)
    fields: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)

    product_card: Mapped[ProductCard] = relationship(back_populates="locales")


class ProductCardReview(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Фиксация согласования конкретной версии и fingerprint."""

    __tablename__ = "product_card_reviews"
    __table_args__ = (UniqueConstraint("product_card_id", "fingerprint", name="uq_card_review_fingerprint"),)

    product_card_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("product_cards.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    card_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False, index=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    fingerprint: Mapped[str] = mapped_column(String(128), nullable=False)
    approval_status: Mapped[str] = mapped_column(String(32), nullable=False)
    reviewer_external_id: Mapped[str | None] = mapped_column(String(128))
    decision_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    comment: Mapped[str | None] = mapped_column(Text)

    product_card: Mapped[ProductCard] = relationship(back_populates="reviews")


class ProductCardChange(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Запрос/факт изменения, породивший новую версию карточки."""

    __tablename__ = "product_card_changes"

    processing_job_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("processing_jobs.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    card_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False, index=True)
    from_version: Mapped[int | None] = mapped_column(Integer)
    to_version: Mapped[int] = mapped_column(Integer, nullable=False)
    from_fingerprint: Mapped[str | None] = mapped_column(String(128))
    to_fingerprint: Mapped[str] = mapped_column(String(128), nullable=False)
    change_source: Mapped[str] = mapped_column(String(64), nullable=False)
    change_payload: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)


class FieldReviewItem(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Элемент очереди проверки отдельного поля/кандидата."""

    __tablename__ = "field_review_items"

    processing_job_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("processing_jobs.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    product_card_id: Mapped[UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("product_cards.id", ondelete="SET NULL"),
    )
    evidence_id: Mapped[UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("field_evidence.id", ondelete="SET NULL"),
    )
    target_field: Mapped[str] = mapped_column(String(128), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="PENDING")
    reason: Mapped[str | None] = mapped_column(Text)
    candidate_value: Mapped[str | None] = mapped_column(Text)


class FieldReviewDecision(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Решение по элементу FieldReview с привязкой к версии карточки."""

    __tablename__ = "field_review_decisions"

    field_review_item_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("field_review_items.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    product_card_id: Mapped[UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("product_cards.id", ondelete="SET NULL"),
    )
    card_id: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True))
    version: Mapped[int | None] = mapped_column(Integer)
    fingerprint: Mapped[str | None] = mapped_column(String(128))
    decision: Mapped[str] = mapped_column(String(32), nullable=False)
    decided_by: Mapped[str | None] = mapped_column(String(128))
    evidence_ids: Mapped[list[Any]] = mapped_column(JSONB, default=list, nullable=False)
    comment: Mapped[str | None] = mapped_column(Text)


class UserClarification(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Уточняющий вопрос пользователю с идемпотентной доставкой ответа."""

    __tablename__ = "user_clarifications"
    __table_args__ = (UniqueConstraint("question_id", name="uq_user_clarifications_question_id"),)

    question_id: Mapped[str] = mapped_column(String(64), nullable=False)
    processing_job_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("processing_jobs.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    scope_type: Mapped[str] = mapped_column(String(64), nullable=False)
    scope_entity_ids: Mapped[list[Any]] = mapped_column(JSONB, default=list, nullable=False)
    target_field: Mapped[str | None] = mapped_column(String(128))
    reason: Mapped[str | None] = mapped_column(Text)
    question_text: Mapped[str] = mapped_column(Text, nullable=False)
    question_params: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    question_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    evidence_id: Mapped[UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("field_evidence.id", ondelete="SET NULL"),
    )
    is_blocking: Mapped[bool] = mapped_column(default=True, nullable=False)
    answer_options: Mapped[list[Any]] = mapped_column(JSONB, default=list, nullable=False)
    answer_text: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="OPEN")
    answered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
