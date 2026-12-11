"""Маршруты внутренней административной панели диагностики обработки (Этап 5).

Доступ — заголовок `X-Admin-Token` (см. `stage5_deps.require_admin`); действия, меняющие состояние,
пишутся в журнал аудита и в outbox вместе с актором.
"""

from app.api.v1.admin.router import router

__all__ = ["router"]
