"""Маршрутизация извлечения по типу источника и модальности (5.2.6)."""

from __future__ import annotations

from app.schemas.enums import ExtractionRoute


def choose_extraction_route(
    *,
    mime_type: str,
    has_text_layer: bool,
    catalog_profile_prefers_deterministic: bool = True,
) -> ExtractionRoute:
    """Выбирает маршрут: deterministic → OCR/layout → LLM по правилам MVP."""
    normalized = mime_type.strip().lower()
    structured = {
        "text/plain",
        "text/csv",
        "application/csv",
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    }
    if normalized in structured or (
        catalog_profile_prefers_deterministic
        and normalized.endswith("+xml") is False
        and normalized
        in {
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            "application/vnd.openxmlformats-officedocument.presentationml.presentation",
        }
    ):
        return ExtractionRoute.DETERMINISTIC

    if normalized == "application/pdf":
        return ExtractionRoute.DETERMINISTIC if has_text_layer else ExtractionRoute.OCR_LAYOUT

    if normalized.startswith("image/"):
        return ExtractionRoute.OCR_LAYOUT

    return ExtractionRoute.LLM
