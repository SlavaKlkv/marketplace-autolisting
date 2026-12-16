"""Маршруты внутренней административной панели диагностики обработки (Этап 5).

Доступ — опциональный заголовок `X-Admin-Token` (см. `stage5_deps.require_admin`); без
`ADMIN_API_TOKEN` панель открыта. Действия, меняющие состояние, пишутся в журнал аудита и в
outbox вместе с актором.
"""

from app.api.v1.admin.router import router

__all__ = ["router"]
