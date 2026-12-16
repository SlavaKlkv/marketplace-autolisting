"""Маршрутизатор внутренней административной панели диагностики обработки."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.api.v1.stage5_deps import require_admin

router = APIRouter(prefix="/admin", tags=["admin"], dependencies=[Depends(require_admin)])

from app.api.v1.admin.routes import artifacts, diagnostics, jobs, restart  # noqa: E402, F401
