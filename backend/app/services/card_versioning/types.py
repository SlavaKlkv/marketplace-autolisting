"""Общие типы и константы версионирования карточек."""

from __future__ import annotations

from dataclasses import dataclass

from app.models import ProductCard
from app.schemas.enums import WorkflowStatus

EDITABLE_TEXT_FIELDS = frozenset({"title", "short_description", "description", "bullets"})
REVIEWABLE_WORKFLOW = frozenset(
    {
        WorkflowStatus.READY_FOR_REVIEW.value,
        WorkflowStatus.PARTIALLY_APPROVED.value,
        WorkflowStatus.APPROVED.value,
    }
)


@dataclass(slots=True)
class VersionResult:
    """Итог операции изменения: актуальная карточка и признак создания новой версии."""

    card: ProductCard
    created: bool
