"""Unit-тесты для Pre-flight Health Audit и отправки алертов с маскированием секретов."""

from __future__ import annotations

import httpx
import pytest

from app.services.health_audit import audit_card_preflight, send_preflight_alerts


def test_audit_card_preflight_statuses() -> None:
    """audit_card_preflight корректно классифицирует ok, warning и error."""
    ok_res = audit_card_preflight(
        {
            "title": "Wireless Mouse Pro",
            "description": "Ergonomic 2.4GHz mouse",
            "price": "29.99",
            "currency": "USD",
            "images": ["https://cdn.example.com/1.jpg"],
        }
    )
    assert ok_res.status == "ok"
    assert ok_res.issues == []

    warn_res = audit_card_preflight(
        {
            "title": "Mouse",
            "description": "",
            "price": "15",
            "currency": "EUR",
            "images": [],
        }
    )
    assert warn_res.status == "warning"
    assert {i.code for i in warn_res.issues} == {"missing_description", "missing_images"}

    err_res = audit_card_preflight({"title": "", "price": "-5", "currency": "US"})
    assert err_res.status == "error"
    assert {"missing_title", "non_positive_price", "invalid_currency"}.issubset({i.code for i in err_res.issues})


@pytest.mark.asyncio
async def test_send_preflight_alerts_masks_secrets_on_error() -> None:
    """При ошибке доставки секреты из webhook URL и bot token маскируются."""
    summary = audit_card_preflight({"title": "", "price": "10", "currency": "USD"})

    def failing_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError(f"cannot reach {request.url}", request=request)

    transport = httpx.MockTransport(failing_handler)
    delivered, errors = await send_preflight_alerts(
        summary,
        card_id="card-42",
        webhook_url="https://user:wh_pass@hooks.example.com/cb?token=wh_tok",
        telegram_bot_token="123456:TG_SECRET_TOKEN",
        telegram_chat_id="999",
        transport=transport,
    )
    assert delivered == []
    assert len(errors) == 2
    joined = " ".join(errors)
    assert "wh_pass" not in joined
    assert "wh_tok" not in joined
    assert "TG_SECRET_TOKEN" not in joined
