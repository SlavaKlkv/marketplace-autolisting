"""HTTP-клиент WooCommerce REST API (`wc/v3` и `wp/v2/media`) с Basic Auth."""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
from typing import Any

import httpx

from app.config import Settings
from app.marketplace.base import ConnectionRequiredError, MarketplaceApiError, MarketplaceTimeoutError


@dataclass(frozen=True, slots=True)
class WooCommerceCredentials:
    """Пара логин + Application Password для REST API WordPress/WooCommerce."""

    username: str
    app_password: str


def load_credentials(settings: Settings) -> WooCommerceCredentials | None:
    """Читает креды: приоритет у переменных окружения, затем JSON-файл от `woocommerce-setup`."""
    username = settings.woocommerce_username.strip()
    app_password = settings.woocommerce_app_password.strip()
    if username and app_password:
        return WooCommerceCredentials(username=username, app_password=app_password)

    creds_path = Path(settings.woocommerce_credentials_file)
    if not creds_path.is_file():
        return None
    try:
        raw = json.loads(creds_path.read_text(encoding="utf-8"))
    except OSError, ValueError:
        return None
    if not isinstance(raw, dict):
        return None
    file_user = str(raw.get("username") or "").strip()
    file_pass = str(raw.get("app_password") or "").strip()
    if file_user and file_pass:
        return WooCommerceCredentials(username=file_user, app_password=file_pass)
    return None


def _extract_error_message(response: httpx.Response) -> str:
    try:
        payload = response.json()
    except ValueError:
        return f"WooCommerce HTTP {response.status_code}: {response.text[:200]}"
    if isinstance(payload, dict):
        code = payload.get("code")
        msg = payload.get("message")
        if code and msg:
            return f"[{code}] {msg}"
        if msg:
            return str(msg)
    return f"WooCommerce HTTP {response.status_code}"


class WooCommerceClient:
    """Синхронный клиент REST API WooCommerce / WordPress."""

    def __init__(
        self,
        settings: Settings,
        *,
        http_client: httpx.Client | None = None,
        credentials: WooCommerceCredentials | None = None,
    ) -> None:
        self.settings = settings
        self.base_url = settings.woocommerce_base_url.rstrip("/")
        self._credentials = credentials if credentials is not None else load_credentials(settings)
        self._owns_client = http_client is None
        self._client = http_client or httpx.Client(timeout=settings.woocommerce_http_timeout_seconds)

    @property
    def has_credentials(self) -> bool:
        """Проверяет, что заданы базовый URL и пара username/app_password."""
        return bool(self.base_url and self._credentials is not None)

    def close(self) -> None:
        """Закрывает собственный `httpx.Client`."""
        if self._owns_client:
            self._client.close()

    def _auth(self) -> tuple[str, str]:
        if self._credentials is None or not self.base_url:
            raise ConnectionRequiredError()
        return (self._credentials.username, self._credentials.app_password)

    def _request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
        content: bytes | None = None,
        headers: dict[str, str] | None = None,
        timeout: float | None = None,
        request_sent_on_timeout: bool = False,
    ) -> Any:
        auth = self._auth()
        url = f"{self.base_url}{path}"
        try:
            response = self._client.request(
                method,
                url,
                auth=auth,
                params=params,
                json=json_body,
                content=content,
                headers=headers,
                timeout=timeout or self.settings.woocommerce_http_timeout_seconds,
            )
        except httpx.TimeoutException as exc:
            raise MarketplaceTimeoutError(
                f"Таймаут запроса к WooCommerce ({method} {path}).",
                request_sent=request_sent_on_timeout,
            ) from exc
        except httpx.TransportError as exc:
            raise MarketplaceTimeoutError(
                f"Сетевая ошибка при обращении к WooCommerce: {exc}",
                request_sent=False,
            ) from exc

        if response.status_code >= 400:
            raise MarketplaceApiError(
                message=_extract_error_message(response),
                status_code=response.status_code,
            )
        if not response.content:
            return None
        return response.json()

    def system_status(self, *, timeout: float = 3.0) -> dict[str, Any]:
        """Проверяет доступность WooCommerce REST API (`GET /wp-json/wc/v3/system_status`)."""
        data = self._request("GET", "/wp-json/wc/v3/system_status", timeout=timeout)
        return dict(data) if isinstance(data, dict) else {}

    def upload_media(self, filename: str, content: bytes, mime_type: str) -> tuple[int, str | None]:
        """Загружает файл в медиатеку WordPress (`POST /wp-json/wp/v2/media`)."""
        safe_name = filename.replace('"', "").replace("\n", "")
        data = self._request(
            "POST",
            "/wp-json/wp/v2/media",
            content=content,
            headers={
                "Content-Disposition": f'attachment; filename="{safe_name}"',
                "Content-Type": mime_type,
            },
            request_sent_on_timeout=True,
        )
        if not isinstance(data, dict) or data.get("id") is None:
            raise MarketplaceApiError(message="WordPress Media API не вернул ID загруженного файла.", status_code=502)
        media_id = int(data["id"])
        source_url = str(data["source_url"]) if data.get("source_url") else None
        return media_id, source_url

    def find_product_by_sku(self, sku: str) -> dict[str, Any] | None:
        """Ищет товар по точному `sku` (`GET /wp-json/wc/v3/products?sku=`)."""
        data = self._request("GET", "/wp-json/wc/v3/products", params={"sku": sku})
        if isinstance(data, list):
            for item in data:
                if isinstance(item, dict) and str(item.get("sku") or "") == sku:
                    return item
        return None

    def create_product(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Создаёт товар (`POST /wp-json/wc/v3/products`)."""
        data = self._request(
            "POST",
            "/wp-json/wc/v3/products",
            json_body=payload,
            request_sent_on_timeout=True,
        )
        return dict(data) if isinstance(data, dict) else {}

    def update_product(self, product_id: int, payload: dict[str, Any]) -> dict[str, Any]:
        """Обновляет существующий товар (`PUT /wp-json/wc/v3/products/{id}`)."""
        data = self._request(
            "PUT",
            f"/wp-json/wc/v3/products/{product_id}",
            json_body=payload,
            request_sent_on_timeout=True,
        )
        return dict(data) if isinstance(data, dict) else {}

    def get_product(self, product_id: int) -> dict[str, Any] | None:
        """Читает карточку товара по ID (`GET /wp-json/wc/v3/products/{id}`)."""
        try:
            data = self._request("GET", f"/wp-json/wc/v3/products/{product_id}")
        except MarketplaceApiError as exc:
            if exc.status_code == 404:
                return None
            raise
        return dict(data) if isinstance(data, dict) else None
