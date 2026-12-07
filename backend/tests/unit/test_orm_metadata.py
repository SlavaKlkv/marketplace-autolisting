"""Проверка регистрации ORM-таблиц в metadata."""

from app.models import Base

REQUIRED_TABLES = {
    "processing_jobs",
    "source_documents",
    "document_pages",
    "document_blocks",
    "document_block_relations",
    "field_evidence",
    "price_observations",
    "product_media",
    "product_match_candidates",
    "catalog_profiles",
    "catalog_profile_assignments",
    "products",
    "product_variants",
    "product_components",
    "product_cards",
    "product_card_locales",
    "product_card_reviews",
    "product_card_changes",
    "field_review_items",
    "field_review_decisions",
    "user_clarifications",
    "processing_stage_runs",
    "processing_issues",
    "ai_usage_records",
    "ocr_cache_entries",
    "ai_result_cache_entries",
    "processing_quality_reports",
    "outbox_events",
    "export_artifacts",
    "marketplace_publications",
    "content_profiles",
    "marketplace_listing_mappings",
    "project_settings",
    "user_preferences",
    "price_conversions",
    "source_catalog_directions",
    "source_catalog_subgroups",
    "assortment_price_segments",
}


def test_all_domain_tables_registered() -> None:
    """Все сущности Этапа 1 присутствуют в SQLAlchemy metadata."""
    names = set(Base.metadata.tables)
    missing = REQUIRED_TABLES - names
    assert not missing, f"Нет таблиц: {sorted(missing)}"


def test_idempotency_unique_constraints_exist() -> None:
    """Ключи идемпотентности Telegram update_id и outbox зафиксированы уникальными ограничениями."""
    job_constraints = {c.name for c in Base.metadata.tables["processing_jobs"].constraints if c.name}
    outbox_constraints = {c.name for c in Base.metadata.tables["outbox_events"].constraints if c.name}
    assert "uq_processing_jobs_telegram_update_id" in job_constraints
    assert "uq_outbox_idempotency_key" in outbox_constraints
