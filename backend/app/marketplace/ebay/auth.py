"""OAuth eBay: client credentials (application token) и refresh token (user token), защита хоста.

Все запросы разрешены только к доменам `*.sandbox.ebay.com`. Строки scope (`https://api.ebay.com/oauth/api_scope`)
— это идентификаторы разрешений, а не хосты: eBay использует их и в Sandbox.
"""

from __future__ import annotations

import base64
from collections.abc import Callable
from dataclasses import dataclass
import threading
import time
from typing import Any
from urllib.parse import urlencode, urlsplit

import httpx

from app.config import Settings
from app.errors import AppError, ErrorCategory
from app.marketplace.base import (
    ConnectionRequiredError,
    MarketplaceApiError,
    MarketplaceTimeoutError,
    ProductionHostBlockedError,
)

SANDBOX_API_BASE = "https://api.sandbox.ebay.com"
SANDBOX_APIM_BASE = "https://apim.sandbox.ebay.com"
SANDBOX_AUTH_BASE = "https://auth.sandbox.ebay.com"
SANDBOX_HOST_SUFFIX = ".sandbox.ebay.com"
TOKEN_PATH = "/identity/v1/oauth2/token"

# Явный список production-хостов нужен только для понятного сообщения об ошибке
PRODUCTION_HOSTS = frozenset(
    {"api.ebay.com", "apiz.ebay.com", "apim.ebay.com", "auth.ebay.com", "auth2.ebay.com", "signin.ebay.com"}
)

APPLICATION_SCOPE = "https://api.ebay.com/oauth/api_scope"
DEFAULT_USER_SCOPES: tuple[str, ...] = (
    "https://api.ebay.com/oauth/api_scope/sell.inventory",
    "https://api.ebay.com/oauth/api_scope/sell.account",
)
_EXPIRY_SKEW_SECONDS = 60.0


def assert_sandbox_url(url: str) -> str:
    """Пропускает только https-URL домена `*.sandbox.ebay.com`; иначе `ProductionHostBlockedError`."""
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    if parts.scheme != "https" or not host.endswith(SANDBOX_HOST_SUFFIX) or parts.username or parts.password:
        hint = " (production-хост eBay)" if host in PRODUCTION_HOSTS else ""
        raise ProductionHostBlockedError(f"Хост {host or url!r} не принадлежит eBay Sandbox{hint}.")
    return url


def assert_sandbox_environment(settings: Settings) -> None:
    """Блокирует работу адаптера при `ebay_env != sandbox` (production в MVP запрещён)."""
    if settings.ebay_env != "sandbox":
        raise ProductionHostBlockedError(
            "EBAY_ENV должен быть `sandbox`: production-ключи и хост eBay не используются."
        )


@dataclass(slots=True)
class CachedToken:
    """Access token с моментом истечения (по монотонным часам)."""

    value: str
    expires_at: float


class EbayAuthError(AppError):
    """Ошибка получения токена (неверные ключи, отозван refresh token)."""

    def __init__(self, message: str, *, status_code: int) -> None:
        super().__init__(
            code="EBAY_AUTH_FAILED",
            message=message,
            category=ErrorCategory.AUTH_CONFIG,
            http_status=401,
        )
        self.status_code = status_code


class EbayTokenProvider:
    """Получает и кеширует application/user токены; потокобезопасен."""

    def __init__(
        self,
        *,
        client_id: str,
        client_secret: str,
        refresh_token: str = "",
        redirect_uri: str = "",
        http_client: httpx.Client,
        base_url: str = SANDBOX_API_BASE,
        clock: Callable[[], float] = time.monotonic,
        cache: dict[str, CachedToken] | None = None,
        timeout: float = 15.0,
    ) -> None:
        self._client_id = client_id
        self._client_secret = client_secret
        self._refresh_token = refresh_token
        self._redirect_uri = redirect_uri
        self._http = http_client
        self._base_url = base_url
        self._clock = clock
        self._cache: dict[str, CachedToken] = cache if cache is not None else {}
        self._timeout = timeout
        self._lock = threading.Lock()

    @classmethod
    def from_settings(
        cls, settings: Settings, http_client: httpx.Client, *, cache: dict[str, CachedToken] | None = None
    ) -> EbayTokenProvider:
        """Создаёт провайдер из `ebay_sandbox_*` настроек (после проверки окружения)."""
        assert_sandbox_environment(settings)
        return cls(
            client_id=settings.ebay_sandbox_client_id,
            client_secret=settings.ebay_sandbox_client_secret,
            refresh_token=settings.ebay_sandbox_refresh_token,
            redirect_uri=settings.ebay_sandbox_redirect_uri,
            http_client=http_client,
            cache=cache,
            timeout=settings.ebay_http_timeout_seconds,
        )

    @property
    def has_application_credentials(self) -> bool:
        """Есть client id/secret (достаточно для Taxonomy/Metadata/Catalog)."""
        return bool(self._client_id and self._client_secret)

    @property
    def has_user_authorization(self) -> bool:
        """Есть refresh token пользователя (нужен для Account/Inventory/Media)."""
        return self.has_application_credentials and bool(self._refresh_token)

    def invalidate(self, kind: str) -> None:
        """Сбрасывает кеш токена (`application` или `user`), например после 401."""
        with self._lock:
            self._cache.pop(self._cache_key(kind), None)

    def _cache_key(self, kind: str) -> str:
        return f"{self._client_id}:{kind}"

    def _basic_header(self) -> str:
        raw = f"{self._client_id}:{self._client_secret}".encode()
        return "Basic " + base64.b64encode(raw).decode("ascii")

    def _post_token(self, data: dict[str, str]) -> dict[str, Any]:
        url = assert_sandbox_url(self._base_url + TOKEN_PATH)
        try:
            response = self._http.post(
                url,
                data=data,
                headers={"Authorization": self._basic_header(), "Content-Type": "application/x-www-form-urlencoded"},
                timeout=self._timeout,
            )
        except httpx.TimeoutException as exc:
            raise MarketplaceTimeoutError("Таймаут при получении OAuth-токена eBay.", request_sent=True) from exc
        except httpx.TransportError as exc:
            raise MarketplaceTimeoutError(
                "Сетевая ошибка при получении OAuth-токена eBay.", request_sent=False
            ) from exc
        if response.status_code >= 500:
            raise MarketplaceApiError(message="OAuth eBay временно недоступен.", status_code=response.status_code)
        if response.status_code != 200:
            raise EbayAuthError(
                "eBay отклонил OAuth-запрос: проверьте ключи Sandbox и refresh token.", status_code=response.status_code
            )
        payload = response.json()
        if not isinstance(payload, dict) or "access_token" not in payload:
            raise EbayAuthError("Некорректный ответ OAuth eBay.", status_code=response.status_code)
        return payload

    def _cached_or_fetch(self, kind: str, data: dict[str, str]) -> str:
        key = self._cache_key(kind)
        with self._lock:
            token = self._cache.get(key)
            if token is not None and token.expires_at > self._clock():
                return token.value
            payload = self._post_token(data)
            lifetime = float(payload.get("expires_in", 7200))
            self._cache[key] = CachedToken(
                value=str(payload["access_token"]), expires_at=self._clock() + max(0.0, lifetime - _EXPIRY_SKEW_SECONDS)
            )
            return self._cache[key].value

    def get_application_token(self) -> str:
        """Client credentials grant; без ключей — `CONNECTION_REQUIRED`."""
        if not self.has_application_credentials:
            raise ConnectionRequiredError()
        return self._cached_or_fetch("application", {"grant_type": "client_credentials", "scope": APPLICATION_SCOPE})

    def get_user_token(self, scopes: tuple[str, ...] = DEFAULT_USER_SCOPES) -> str:
        """Refresh token grant; без refresh token — `CONNECTION_REQUIRED`."""
        if not self.has_user_authorization:
            raise ConnectionRequiredError()
        return self._cached_or_fetch(
            "user", {"grant_type": "refresh_token", "refresh_token": self._refresh_token, "scope": " ".join(scopes)}
        )

    def exchange_authorization_code(self, code: str) -> dict[str, Any]:
        """Обменивает authorization code на пару access/refresh token (одноразовая настройка подключения)."""
        if not self.has_application_credentials or not self._redirect_uri:
            raise ConnectionRequiredError()
        return self._post_token({"grant_type": "authorization_code", "code": code, "redirect_uri": self._redirect_uri})

    def build_consent_url(self, *, state: str, scopes: tuple[str, ...] = DEFAULT_USER_SCOPES) -> str:
        """URL согласия пользователя в Sandbox (`redirect_uri` — RuName из Developer Portal)."""
        if not self._client_id or not self._redirect_uri:
            raise ConnectionRequiredError()
        query = urlencode(
            {
                "client_id": self._client_id,
                "response_type": "code",
                "redirect_uri": self._redirect_uri,
                "scope": " ".join(scopes),
                "state": state,
            }
        )
        return assert_sandbox_url(f"{SANDBOX_AUTH_BASE}/oauth2/authorize") + "?" + query
