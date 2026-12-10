"""После `source_parse`: extract → structure → card_content до READY_FOR_REVIEW.

Публикация на маркетплейс и автосогласование сюда не входят — это шаг оператора.
"""

from app.services.job_pipeline.cards import facts_for_product
from app.services.job_pipeline.runner import continue_after_parse
from app.services.job_pipeline.stages import PipelineResult

_facts_for_product = facts_for_product

__all__ = [
    "PipelineResult",
    "_facts_for_product",
    "continue_after_parse",
    "facts_for_product",
]
