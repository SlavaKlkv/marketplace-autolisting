"""Текст ответа бота после публикации карточки в магазин."""

from __future__ import annotations

from typing import Any

from app.channels.telegram_format import escape_html
from app.channels.telegram_notifier import extract_listing_links
from app.schemas.enums import PublicationStatus

_STATUS_LABELS = {
    PublicationStatus.PUBLISHED.value: "Опубликовано",
    PublicationStatus.UNCONFIRMED.value: "Не подтверждено магазином",
    PublicationStatus.SUBMITTED.value: "Отправлено в магазин",
    PublicationStatus.FAILED.value: "Не опубликовано",
}


def _result_field(result: Any, name: str, default: Any = None) -> Any:
    """Поле `CardPublicationResult`/`PublishResult`/dict без привязки к типу."""
    if isinstance(result, dict):
        return result.get(name, default)
    return getattr(result, name, default)


def format_publish_reply(result: Any) -> str:
    """Собирает ответ на кнопку «Опубликовать в магазин»: ссылки при успехе, причину при отказе."""
    listing, admin = extract_listing_links(result)
    raw_status = _result_field(result, "status")
    status_value = str(raw_status) if raw_status is not None else ""
    lines = ["<b>Публикация</b>"]
    if status_value:
        label = _STATUS_LABELS.get(status_value, status_value)
        lines.append(f"Статус: {escape_html(label)}")

    error_code = _result_field(result, "error_code")
    error_message = _result_field(result, "error_message") or _result_field(result, "message")
    if error_message:
        lines.append(f"Причина: {escape_html(str(error_message))}")
    elif error_code:
        lines.append(f"Причина: {escape_html(str(error_code))}")

    if listing:
        lines.append(f'<a href="{escape_html(listing)}">Открыть в магазине</a>')
    if admin:
        lines.append(f'<a href="{escape_html(admin)}">Админка</a>')
    if len(lines) == 1:
        lines.append("Готово")
    return "\n".join(lines)
