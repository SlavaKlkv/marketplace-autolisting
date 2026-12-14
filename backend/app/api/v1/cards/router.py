"""Маршрутизатор API карточек (Этап 5)."""

from __future__ import annotations

from fastapi import APIRouter

router = APIRouter(prefix="/cards", tags=["cards"])


def _register_route_modules() -> None:
    """Статические маршруты регистрируются до `/{card_id}`."""
    # isort: off
    import app.api.v1.cards.routes.bulk as _bulk  # noqa: F401
    import app.api.v1.cards.routes.clarifications as _clarifications  # noqa: F401
    import app.api.v1.cards.routes.fx as _fx  # noqa: F401
    import app.api.v1.cards.routes.review as _review  # noqa: F401
    import app.api.v1.cards.routes.media as _media  # noqa: F401
    import app.api.v1.cards.routes.core as _core  # noqa: F401
    # isort: on


_register_route_modules()
