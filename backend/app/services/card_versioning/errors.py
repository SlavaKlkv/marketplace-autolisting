"""Ошибки слоя версионирования карточек."""

from __future__ import annotations

from app.errors import AppError, ErrorCategory


def business_error(code: str, message: str, status: int = 409) -> AppError:
    """Бизнес-ошибка без повтора (валидация / конфликт версии)."""
    return AppError(
        code=code,
        message=message,
        category=ErrorCategory.BUSINESS_VALIDATION,
        http_status=status,
        retryable=False,
    )


def stale_approval_error() -> AppError:
    """Единая ошибка устаревшего подтверждения (версия или fingerprint не совпадают с актуальной)."""
    return business_error(
        "STALE_APPROVAL",
        "Карточка изменилась после открытия: обновите данные и подтвердите актуальную версию.",
    )
