"""Защита фактов: внешние и AI-значения не перезаписывают факты без подтверждения."""

from typing import Any

from app.schemas.enums import AssociationStatus, EvidenceSourceType, FactConfirmationSource

_TRUSTED_SOURCES = frozenset({EvidenceSourceType.SOURCE_DOCUMENT, EvidenceSourceType.USER_INPUT})


class FactOverwriteBlocked(PermissionError):
    """Запись в факт запрещена политикой доверия к источнику."""


def can_overwrite(
    *,
    source_type: EvidenceSourceType,
    association_status: AssociationStatus,
    confirmation_source: FactConfirmationSource = FactConfirmationSource.NONE,
) -> bool:
    """Писать в факты можно только при статусе CONFIRMED.

    Источники SOURCE_DOCUMENT и USER_INPUT допускаются сами по себе; EXTERNAL_WEB и
    AI_GENERATED — только при явном подтверждении пользователем.
    """
    if association_status != AssociationStatus.CONFIRMED:
        return False
    if source_type in _TRUSTED_SOURCES:
        return True
    return confirmation_source == FactConfirmationSource.USER_CONFIRMED


def apply_confirmed_fact(
    facts: dict[str, Any],
    target_field: str,
    value: Any,
    *,
    source_type: EvidenceSourceType,
    association_status: AssociationStatus,
    confirmation_source: FactConfirmationSource = FactConfirmationSource.NONE,
) -> dict[str, Any]:
    """Возвращает новую копию фактов с записанным значением или бросает `FactOverwriteBlocked`."""
    if not can_overwrite(
        source_type=source_type,
        association_status=association_status,
        confirmation_source=confirmation_source,
    ):
        raise FactOverwriteBlocked(
            f"Запись поля '{target_field}' запрещена: {source_type.value}/{association_status.value}"
        )
    updated = dict(facts)
    updated[target_field] = value
    return updated
