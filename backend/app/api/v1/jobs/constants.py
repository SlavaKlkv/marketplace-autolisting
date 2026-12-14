"""Константы статусов workflow для управления задачами."""

from __future__ import annotations

from app.schemas.enums import WorkflowStatus

ACTIVE_PROCESS_STATUSES = (
    WorkflowStatus.DRAFT.value,
    WorkflowStatus.AWAITING_UPLOAD.value,
    WorkflowStatus.SCANNING.value,
    WorkflowStatus.PROCESSING.value,
    WorkflowStatus.RETRYING_FILES.value,
    WorkflowStatus.MATCHING.value,
    WorkflowStatus.WEB_ENRICHMENT.value,
    WorkflowStatus.GENERATING_CARDS.value,
    WorkflowStatus.PAUSED.value,
    WorkflowStatus.AWAITING_CLARIFICATION.value,
    WorkflowStatus.AWAITING_AI_DECISION.value,
    WorkflowStatus.EXPORTING.value,
)

PAUSABLE_PROCESS_STATUSES = (
    WorkflowStatus.SCANNING.value,
    WorkflowStatus.PROCESSING.value,
    WorkflowStatus.RETRYING_FILES.value,
    WorkflowStatus.MATCHING.value,
    WorkflowStatus.WEB_ENRICHMENT.value,
    WorkflowStatus.GENERATING_CARDS.value,
)
