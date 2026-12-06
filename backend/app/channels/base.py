"""Базовый контракт `InputChannel` для изоляции бизнес-логики от конкретного мессенджера или веб-клиента."""

from typing import Protocol


class InputChannel(Protocol):
    """Единый интерфейс входящего канала пользовательских запросов и уведомлений."""

    async def send_text(self, recipient_id: str, text: str) -> None:
        """Отправляет текстовое сообщение пользователю."""
        ...

    async def send_upload_prompt(self, recipient_id: str, job_id: str, webapp_url: str) -> None:
        """Отправляет пользователю кнопку открытия интерфейса загрузки Mini App."""
        ...
