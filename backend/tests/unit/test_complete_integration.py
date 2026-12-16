"""Интеграционные unit-тесты для preflight/notify (gather_bounded + send_preflight_alerts) и ModelRing в text_router."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest

from app.api.v1.cards.routes.bulk import (
    BulkPreflightNotifyRequest,
    PreflightNotifyRequest,
    bulk_notify_card_preflight,
    notify_card_preflight,
)
from app.errors import AppError, ErrorCategory
from app.providers.text_router import ResilientTextRouter


@pytest.mark.asyncio
async def test_notify_card_preflight_and_bulk_gather_bounded() -> None:
    """notify_card_preflight и bulk_notify_card_preflight вызывают audit_card_preflight и send_preflight_alerts."""
    cid1, cid2 = uuid4(), uuid4()
    fake_card = SimpleNamespace(payload={"fields": {"title": "Lamp", "price": "10", "currency": "USD"}})

    with (
        patch("app.api.v1.cards.routes.bulk.versioning.get_latest_card", return_value=fake_card),
        patch(
            "app.api.v1.cards.routes.bulk.send_preflight_alerts",
            new=AsyncMock(return_value=(["webhook"], [])),
        ) as mock_send,
    ):
        single = await notify_card_preflight(
            cid1,
            PreflightNotifyRequest(require_images=False, webhook_url="https://hooks.example.com/a"),
            session=SimpleNamespace(),  # type: ignore[arg-type]
        )
        assert single.card_id == str(cid1)
        assert single.delivered == ["webhook"]

        bulk = await bulk_notify_card_preflight(
            BulkPreflightNotifyRequest(
                card_ids=[cid1, cid2],
                require_images=False,
                webhook_url="https://hooks.example.com/a",
                concurrency_limit=2,
            ),
            session=SimpleNamespace(),  # type: ignore[arg-type]
        )
        assert [item.card_id for item in bulk] == [str(cid1), str(cid2)]
        assert mock_send.await_count == 3


def test_text_router_generate_structured_via_ring_respects_budget() -> None:
    """generate_structured с budget_reserve_fn переключается через ModelRing на бесплатную модель."""
    router = ResilientTextRouter(
        openrouter_api_key="k",
        model_priority="openrouter:paid-pro,openrouter:free-flash:free",
    )

    def reserve(slot: object) -> None:
        if getattr(slot, "model_id", "") == "paid-pro":
            raise AppError(
                code="AI_BUDGET_EXCEEDED",
                message="budget exceeded",
                category=ErrorCategory.BUSINESS_VALIDATION,
                http_status=402,
            )

    with patch.object(router, "_call_candidate", return_value={"ok": True}) as mock_call:
        result = router.generate_structured(
            prompt="extract",
            schema_name="card",
            payload={},
            budget_reserve_fn=reserve,
        )
    assert result == {"ok": True}
    called_candidate = mock_call.call_args.args[0]
    assert called_candidate.model == "free-flash:free"
