"""Ответ бота на кнопку «Опубликовать в магазин»: успех, отказ и причина ошибки."""

from __future__ import annotations

from uuid import uuid4

from app.channels.telegram_publish_format import format_publish_reply
from app.schemas.enums import PublicationStatus
from app.services.marketplace_publishing.schemas import CardPublicationResult


def _result(**overrides: object) -> CardPublicationResult:
    kwargs: dict[str, object] = {"card_id": uuid4(), "status": PublicationStatus.FAILED}
    kwargs.update(overrides)
    return CardPublicationResult(**kwargs)  # type: ignore[arg-type]


def test_publish_reply_published_shows_links() -> None:
    result = _result(
        status=PublicationStatus.PUBLISHED,
        listing_url="https://shop.example/product/1/",
        admin_url="https://shop.example/wp-admin/post.php?post=1&action=edit",
    )
    text = format_publish_reply(result)
    assert "<b>Публикация</b>" in text
    assert "Статус: Опубликовано" in text
    assert "Причина" not in text
    assert "Открыть в магазине" in text
    assert "Админка" in text


def test_publish_reply_connection_required_shows_reason_not_bare_status() -> None:
    result = _result(
        error_code="CONNECTION_REQUIRED",
        error_message="Подключение к магазину WooCommerce не настроено.",
    )
    text = format_publish_reply(result)
    assert "Статус: Не опубликовано" in text
    assert "Причина: Подключение к магазину WooCommerce не настроено." in text
    assert "FAILED" not in text


def test_publish_reply_unconfirmed_and_error_code_fallback() -> None:
    unconfirmed = _result(status=PublicationStatus.UNCONFIRMED, error_code="READBACK_MISMATCH")
    text = format_publish_reply(unconfirmed)
    assert "Статус: Не подтверждено магазином" in text
    assert "Причина: READBACK_MISMATCH" in text

    no_status = format_publish_reply({"error_code": "API_ERROR", "message": "WooCommerce HTTP 500"})
    assert "Причина: WooCommerce HTTP 500" in no_status


def test_publish_reply_escapes_html() -> None:
    result = _result(error_message="<script>alert(1)</script>")
    text = format_publish_reply(result)
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in text
    assert "<script>" not in text
