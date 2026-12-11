"""MarketplaceListingMapping: конфигурация и применение (обратная совместимость импортов)."""

from app.export.mapping_config import (
    UNCLASSIFIED,
    FieldRule,
    ListingMapping,
    ListingMappingConfig,
    MappingValidationError,
    Transform,
    compute_fingerprint,
    find_mapping_file,
    load_mapping,
    parse_mapping,
    upsert_mapping,
)
from app.export.mapping_engine import ExportCard, apply_mapping, resolve_group

__all__ = [
    "UNCLASSIFIED",
    "ExportCard",
    "FieldRule",
    "ListingMapping",
    "ListingMappingConfig",
    "MappingValidationError",
    "Transform",
    "apply_mapping",
    "compute_fingerprint",
    "find_mapping_file",
    "load_mapping",
    "parse_mapping",
    "resolve_group",
    "upsert_mapping",
]
