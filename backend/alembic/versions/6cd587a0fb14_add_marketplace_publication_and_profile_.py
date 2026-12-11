"""add marketplace publication and profile tables

Revision ID: 6cd587a0fb14
Revises: 20260329_0001
Create Date: 2026-12-09 16:58:43.543123
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "6cd587a0fb14"
down_revision: str | Sequence[str] | None = "20260329_0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _existing_tables() -> set[str]:
    bind = op.get_bind()
    return set(sa.inspect(bind).get_table_names())


def upgrade() -> None:
    """Применение миграции."""
    existing = _existing_tables()

    if "content_profiles" not in existing:
        op.create_table(
            "content_profiles",
            sa.Column("code", sa.String(length=128), nullable=False),
            sa.Column("version", sa.String(length=64), nullable=False),
            sa.Column("status", sa.String(length=32), nullable=False),
            sa.Column("category_code", sa.String(length=128), nullable=True),
            sa.Column("locale", sa.String(length=16), nullable=True),
            sa.Column("config", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
            sa.Column("fingerprint", sa.String(length=128), nullable=False),
            sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
            sa.PrimaryKeyConstraint("id", name=op.f("pk_content_profiles")),
            sa.UniqueConstraint("code", "version", name="uq_content_profiles_code_version"),
        )
        op.create_index(op.f("ix_content_profiles_code"), "content_profiles", ["code"], unique=False)

    if "marketplace_listing_mappings" not in existing:
        op.create_table(
            "marketplace_listing_mappings",
            sa.Column("code", sa.String(length=128), nullable=False),
            sa.Column("version", sa.String(length=64), nullable=False),
            sa.Column("status", sa.String(length=32), nullable=False),
            sa.Column("adapter_key", sa.String(length=64), nullable=False),
            sa.Column("marketplace_id", sa.String(length=64), nullable=False),
            sa.Column("external_category_id", sa.String(length=128), nullable=True),
            sa.Column("config", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
            sa.Column("fingerprint", sa.String(length=128), nullable=False),
            sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
            sa.PrimaryKeyConstraint("id", name=op.f("pk_marketplace_listing_mappings")),
            sa.UniqueConstraint("code", "version", name="uq_marketplace_listing_mappings_code_version"),
        )
        op.create_index(
            op.f("ix_marketplace_listing_mappings_code"),
            "marketplace_listing_mappings",
            ["code"],
            unique=False,
        )

    if "marketplace_publications" not in existing:
        op.create_table(
            "marketplace_publications",
            sa.Column("processing_job_id", sa.UUID(), nullable=False),
            sa.Column("product_card_id", sa.UUID(), nullable=False),
            sa.Column("product_card_version", sa.Integer(), nullable=False),
            sa.Column("adapter_key", sa.String(length=64), nullable=False),
            sa.Column("marketplace_id", sa.String(length=64), nullable=False),
            sa.Column("external_category_id", sa.String(length=128), nullable=True),
            sa.Column("mapping_version", sa.String(length=64), nullable=True),
            sa.Column("external_item_id", sa.String(length=128), nullable=True),
            sa.Column("external_offer_id", sa.String(length=128), nullable=True),
            sa.Column("external_listing_id", sa.String(length=128), nullable=True),
            sa.Column("idempotency_key", sa.String(length=255), nullable=False),
            sa.Column("approved_fingerprint", sa.String(length=128), nullable=False),
            sa.Column("publication_status", sa.String(length=32), nullable=False),
            sa.Column("compliance_status", sa.String(length=32), nullable=False),
            sa.Column("payload_checksum", sa.String(length=64), nullable=True),
            sa.Column("media_manifest", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
            sa.Column("adapter_metadata", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
            sa.Column("request_payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
            sa.Column("response_payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
            sa.Column("error_details", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
            sa.Column("lease_until", sa.DateTime(timezone=True), nullable=True),
            sa.Column("leased_by", sa.String(length=128), nullable=True),
            sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
            sa.ForeignKeyConstraint(
                ["processing_job_id"],
                ["processing_jobs.id"],
                name=op.f("fk_marketplace_publications_processing_job_id_processing_jobs"),
                ondelete="CASCADE",
            ),
            sa.ForeignKeyConstraint(
                ["product_card_id"],
                ["product_cards.id"],
                name=op.f("fk_marketplace_publications_product_card_id_product_cards"),
                ondelete="CASCADE",
            ),
            sa.PrimaryKeyConstraint("id", name=op.f("pk_marketplace_publications")),
            sa.UniqueConstraint("idempotency_key", name="uq_marketplace_publication_idempotency"),
        )
        op.create_index(
            op.f("ix_marketplace_publications_processing_job_id"),
            "marketplace_publications",
            ["processing_job_id"],
            unique=False,
        )
        op.create_index(
            op.f("ix_marketplace_publications_product_card_id"),
            "marketplace_publications",
            ["product_card_id"],
            unique=False,
        )


def downgrade() -> None:
    """Откат миграции."""
    existing = _existing_tables()
    if "marketplace_publications" in existing:
        op.drop_index(op.f("ix_marketplace_publications_product_card_id"), table_name="marketplace_publications")
        op.drop_index(op.f("ix_marketplace_publications_processing_job_id"), table_name="marketplace_publications")
        op.drop_table("marketplace_publications")
    if "marketplace_listing_mappings" in existing:
        op.drop_index(op.f("ix_marketplace_listing_mappings_code"), table_name="marketplace_listing_mappings")
        op.drop_table("marketplace_listing_mappings")
    if "content_profiles" in existing:
        op.drop_index(op.f("ix_content_profiles_code"), table_name="content_profiles")
        op.drop_table("content_profiles")
