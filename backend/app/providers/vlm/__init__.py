"""Пакет VLM-провайдеров, рендеринга PDF и отказоустойчивого маршрутизатора."""

from app.providers.vlm.clients import GeminiVisionProvider, OpenRouterVisionProvider
from app.providers.vlm.parsing import _clean_vlm_product
from app.providers.vlm.pdf_render import iter_pdf_pages_jpeg, render_pdf_pages_jpeg
from app.providers.vlm.resilience import (
    AIMDThrottle,
    ModelCooldownTracker,
    OpenRouterFreeModelDiscovery,
)
from app.providers.vlm.router import ModelCandidate, ResilientVisionRouter, parse_vlm_model_priority

__all__ = [
    "AIMDThrottle",
    "GeminiVisionProvider",
    "ModelCandidate",
    "ModelCooldownTracker",
    "OpenRouterFreeModelDiscovery",
    "OpenRouterVisionProvider",
    "ResilientVisionRouter",
    "_clean_vlm_product",
    "iter_pdf_pages_jpeg",
    "parse_vlm_model_priority",
    "render_pdf_pages_jpeg",
]
