"""Базовый контракт `MarketplaceAdapter` (раздел 5.10 ТЗ)."""

from typing import Any, Protocol


class MarketplaceAdapter(Protocol):
    """Унифицированный интерфейс передачи карточек и цен в целевой маркетплейс."""

    marketplace_code: str

    def submit_card(self, *, card_payload: dict[str, Any], idempotency_key: str) -> dict[str, Any]:
        """Передаёт согласованную версию карточки и возвращает статус с идентификаторами площадки."""
        ...
