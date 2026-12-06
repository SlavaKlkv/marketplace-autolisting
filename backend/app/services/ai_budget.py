"""Резервирование бюджета AI до платного вызова модели."""

from __future__ import annotations

from decimal import Decimal
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.errors import AppError, ErrorCategory
from app.models import AIUsageRecord, ProcessingJob


class AIBudgetService:
    """Контроль max_ai_budget_per_job через AIUsageRecord."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def reserved_total(self, processing_job_id: UUID) -> Decimal:
        """Сумма reserved/actual по задаче."""
        stmt = select(func.coalesce(func.sum(AIUsageRecord.reserved_amount), 0)).where(
            AIUsageRecord.processing_job_id == processing_job_id
        )
        value = self._session.execute(stmt).scalar_one()
        return Decimal(str(value))

    def reserve(
        self,
        *,
        processing_job_id: UUID,
        provider: str,
        model_id: str,
        operation: str,
        amount: Decimal,
        currency_code: str,
        request_fingerprint: str | None = None,
    ) -> AIUsageRecord:
        """Резервирует бюджет; при исчерпании или сбое записи блокирует вызов."""
        job = self._session.get(ProcessingJob, processing_job_id)
        if job is None:
            raise AppError(
                code="JOB_NOT_FOUND",
                message="Задача обработки не найдена.",
                category=ErrorCategory.BUSINESS_VALIDATION,
                http_status=404,
                retryable=False,
            )
        current = self.reserved_total(processing_job_id)
        if current + amount > job.max_ai_budget:
            raise AppError(
                code="AI_BUDGET_EXCEEDED",
                message="Исчерпан бюджет AI для задачи.",
                category=ErrorCategory.BUSINESS_VALIDATION,
                http_status=402,
                retryable=False,
            )
        record = AIUsageRecord(
            processing_job_id=processing_job_id,
            provider=provider,
            model_id=model_id,
            operation=operation,
            reserved_amount=amount,
            currency_code=currency_code,
            cost_status="reserved",
            request_fingerprint=request_fingerprint,
        )
        try:
            self._session.add(record)
            self._session.flush()
        except Exception as exc:
            self._session.rollback()
            raise AppError(
                code="AI_USAGE_RECORD_FAILED",
                message="Не удалось зафиксировать AIUsageRecord; платный вызов заблокирован.",
                category=ErrorCategory.INFRASTRUCTURE,
                http_status=503,
                retryable=True,
            ) from exc
        return record
