"""Минимальный набор агентов: оркестратор, Catalog Extraction, Product Structuring, Card Content."""

from app.agents.contracts import (
    CardContentInput,
    CardContentResult,
    CatalogExtractionInput,
    CatalogExtractionResult,
    ProductStructuringInput,
    ProductStructuringResult,
)

__all__ = [
    "CardContentInput",
    "CardContentResult",
    "CatalogExtractionInput",
    "CatalogExtractionResult",
    "ProductStructuringInput",
    "ProductStructuringResult",
]
