"""Единая точка исходящих HTTP-вызовов eBay: токены, хост-гард, лимитер и разбор ошибок."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Literal

import httpx

from app.marketplace.base import MarketplaceApiError, MarketplaceTimeoutError
from app.marketplace.ebay.auth import (
    SANDBOX_API_BASE,
    SANDBOX_APIM_BASE,
    EbayTokenProvider,
    assert_sandbox_url,
)
from app.marketplace.ebay.rate_limit import EbayRateLimiter, OperationReservation

HostKind = Literal["api", "apim"]
TokenKind = Literal["application", "user"]

_BASES: Mapping[str, str] = {"api": SANDBOX_API_BASE, "apim": SANDBOX_APIM_BASE}


def _parse_errors(response: httpx.Response) -> list[dict[str, Any]]:
    """Достаёт список `errors` из тела ответа eBay (если тело — валидный JSON)."""
    try:
        body = response.json()
    except ValueError:
        return []
    errors = body.get("errors") if isinstance(body, dict) else None
    return [item for item in errors if isinstance(item, dict)] if isinstance(errors, list) else []


class EbayHttp:
    """Обёртка над `httpx.Client` для вызовов eBay Sandbox."""

    def __init__(
        self,
        *,
        client: httpx.Client,
        tokens: EbayTokenProvider,
        limiter: EbayRateLimiter,
        marketplace_id: str,
        timeout: float = 15.0,
    ) -> None:
        self.client = client
        self.tokens = tokens
        self.limiter = limiter
        self.marketplace_id = marketplace_id
        self._timeout = timeout

    def request(
        self,
        method: str,
        path: str,
        *,
        bucket: str = "default",
        token: TokenKind = "user",
        host: HostKind = "api",
        params: Mapping[str, Any] | None = None,
        json: Any = None,
        headers: Mapping[str, str] | None = None,
        expected: tuple[int, ...] = (200,),
        reservation: OperationReservation | None = None,
        marketplace_header: bool = False,
    ) -> httpx.Response:
        """Выполняет вызов; статус вне `expected` превращается в `MarketplaceApiError`.

        Один повтор допускается только после 401 (токен мог истечь раньше расчётного срока).
        """
        url = assert_sandbox_url(_BASES[host] + path)
        for attempt in (0, 1):
            access = self.tokens.get_application_token() if token == "application" else self.tokens.get_user_token()
            if reservation is not None and reservation.bucket == bucket and reservation.remaining > 0:
                reservation.consume(1)
            else:
                self.limiter.reserve(bucket, 1)
            request_headers = {"Authorization": f"Bearer {access}", "Accept": "application/json"}
            if marketplace_header:
                request_headers["X-EBAY-C-MARKETPLACE-ID"] = self.marketplace_id
            request_headers.update(headers or {})
            try:
                response = self.client.request(
                    method, url, params=params, json=json, headers=request_headers, timeout=self._timeout
                )
            except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
                raise MarketplaceTimeoutError("Не удалось соединиться с eBay.", request_sent=False) from exc
            except httpx.TransportError as exc:
                # Таймаут чтения/записи или обрыв: запрос мог дойти до eBay, исход неизвестен
                raise MarketplaceTimeoutError("Таймаут/обрыв соединения с eBay.", request_sent=True) from exc
            if response.status_code == 401 and attempt == 0:
                self.tokens.invalidate(token)
                continue
            break
        if response.status_code == 429:
            retry_after = _retry_after(response)
            self.limiter.penalize(bucket, retry_after)
            raise MarketplaceApiError(
                message="eBay вернул 429: превышен лимит вызовов.",
                status_code=429,
                errors=_parse_errors(response),
                retry_after=retry_after,
            )
        if response.status_code not in expected:
            errors = _parse_errors(response)
            detail = "; ".join(str(err.get("message", err.get("errorId", ""))) for err in errors[:3])
            raise MarketplaceApiError(
                message=f"eBay вернул {response.status_code} для {method} {path}" + (f": {detail}" if detail else ""),
                status_code=response.status_code,
                errors=errors,
            )
        return response

    def get_json(self, path: str, **kwargs: Any) -> dict[str, Any]:
        """GET с разбором JSON-объекта."""
        response = self.request("GET", path, **kwargs)
        payload = response.json()
        return payload if isinstance(payload, dict) else {}


def _retry_after(response: httpx.Response) -> float:
    """Секунды из `Retry-After` (по умолчанию 1 с)."""
    try:
        return max(0.0, float(response.headers.get("Retry-After", "1")))
    except ValueError:
        return 1.0
