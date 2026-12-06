"""ORM-модели товарной схемы и расширяемых справочников."""

from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import ForeignKey, Numeric, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class SourceCatalogDirectionEntry(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Расширяемый справочник направления исходного каталога."""

    __tablename__ = "source_catalog_directions"

    code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    is_active: Mapped[bool] = mapped_column(default=True, nullable=False)


class SourceCatalogSubgroupEntry(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Расширяемый справочник подгруппы исходного каталога."""

    __tablename__ = "source_catalog_subgroups"

    code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    direction_code: Mapped[str | None] = mapped_column(String(64))
    is_active: Mapped[bool] = mapped_column(default=True, nullable=False)


class AssortmentPriceSegmentEntry(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Расширяемый справочник ценового сегмента ассортимента."""

    __tablename__ = "assortment_price_segments"

    code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    is_active: Mapped[bool] = mapped_column(default=True, nullable=False)


class Product(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Товарная модель либо самостоятельная продаваемая позиция."""

    __tablename__ = "products"

    processing_job_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("processing_jobs.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    entity_role: Mapped[str] = mapped_column(String(64), nullable=False)
    manufacturer_model_code: Mapped[str | None] = mapped_column(String(255))
    brand_name: Mapped[str | None] = mapped_column(String(255))
    manufacturer_name: Mapped[str | None] = mapped_column(String(255))
    title_raw: Mapped[str | None] = mapped_column(Text)
    title_normalized: Mapped[str | None] = mapped_column(Text)
    source_language: Mapped[str | None] = mapped_column(String(16))
    category_code: Mapped[str | None] = mapped_column(String(128))
    category_path: Mapped[str | None] = mapped_column(String(512))
    # Идентификаторы позиции и GTIN только если Product сама продаваемая
    source_product_code: Mapped[str | None] = mapped_column(String(255))
    gtin: Mapped[str | None] = mapped_column(String(32))
    source_price_amount: Mapped[Decimal | None] = mapped_column(Numeric(18, 6))
    source_price_currency: Mapped[str | None] = mapped_column(String(3))
    source_catalog_direction: Mapped[str | None] = mapped_column(String(64))
    source_catalog_subgroup: Mapped[str | None] = mapped_column(String(64))
    assortment_price_segment: Mapped[str | None] = mapped_column(String(64))
    attributes: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    source_metadata_raw: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)

    variants: Mapped[list[ProductVariant]] = relationship(back_populates="product")
    components: Mapped[list[ProductComponent]] = relationship(
        back_populates="parent_product",
        foreign_keys="ProductComponent.parent_product_id",
    )


class ProductVariant(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Конкретное продаваемое исполнение модели."""

    __tablename__ = "product_variants"
    __table_args__ = (UniqueConstraint("product_id", "source_product_code", name="uq_variant_product_code"),)

    product_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("products.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    source_product_code: Mapped[str | None] = mapped_column(String(255))
    gtin: Mapped[str | None] = mapped_column(String(32))
    title_raw: Mapped[str | None] = mapped_column(Text)
    title_normalized: Mapped[str | None] = mapped_column(Text)
    color: Mapped[str | None] = mapped_column(String(128))
    material: Mapped[str | None] = mapped_column(String(128))
    configuration: Mapped[str | None] = mapped_column(String(255))
    dimensions: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    attributes: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    source_price_amount: Mapped[Decimal | None] = mapped_column(Numeric(18, 6))
    source_price_currency: Mapped[str | None] = mapped_column(String(3))
    price_qualifier: Mapped[str | None] = mapped_column(String(64))
    price_basis: Mapped[str | None] = mapped_column(String(64))
    source_catalog_direction: Mapped[str | None] = mapped_column(String(64))
    source_catalog_subgroup: Mapped[str | None] = mapped_column(String(64))
    assortment_price_segment: Mapped[str | None] = mapped_column(String(64))
    source_metadata_raw: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)

    product: Mapped[Product] = relationship(back_populates="variants")


class ProductComponent(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Связь комплекта/модели с компонентом или аксессуаром."""

    __tablename__ = "product_components"

    parent_product_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("products.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    component_product_id: Mapped[UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("products.id", ondelete="SET NULL"),
    )
    component_variant_id: Mapped[UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("product_variants.id", ondelete="SET NULL"),
    )
    relation_type: Mapped[str] = mapped_column(String(64), nullable=False)
    quantity: Mapped[Decimal | None] = mapped_column(Numeric(18, 6))
    notes: Mapped[str | None] = mapped_column(Text)

    parent_product: Mapped[Product] = relationship(
        back_populates="components",
        foreign_keys=[parent_product_id],
    )
