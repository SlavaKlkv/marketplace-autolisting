"""Административный диагностический endpoint с авто-маскированием секретов."""

from __future__ import annotations

from typing import Any

from fastapi import Depends

from app.api.v1.admin.router import router
from app.config import Settings, get_settings
from app.services.diagnostics import build_diagnostics_report


@router.get(
    "/diagnostics",
    summary="Диагностический срез системы с авто-маскированием секретов",
)
def get_admin_diagnostics(
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Возвращает статус инфраструктурных компонентов и санитизированный срез конфигурации."""
    return build_diagnostics_report(settings)
