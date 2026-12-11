"""Ограниченная загрузка внешних страниц: каждый переход проходит через `UrlPolicy`."""

from typing import Any
from urllib.parse import urljoin, urlsplit

import httpx

from app.enrichment.sanitize import sanitize_excerpt
from app.enrichment.url_policy import UrlPolicy

_REDIRECT_CODES = frozenset({301, 302, 303, 307, 308})
_TEXT_TYPES = ("text/html", "text/plain", "application/xhtml+xml")


class PageFetchError(RuntimeError):
    """Страницу не удалось безопасно загрузить (политика, сеть, размер, тип)."""

    def __init__(self, code: str, message: str = "") -> None:
        super().__init__(message or code)
        self.code = code


class PolicyPageFetcher:
    """Загружает страницу с проверкой URL до запроса и на каждом редиректе, лимитом размера и таймаутом.

    Лимит числа редиректов задаётся в `UrlPolicy`. DNS-pinning не выполняется: для защиты от
    DNS-rebinding выше по стеку нужен egress-прокси/фаервол.
    """

    def __init__(
        self,
        policy: UrlPolicy,
        *,
        client: httpx.Client | None = None,
        max_bytes: int = 1_048_576,
        timeout_seconds: float = 10.0,
        max_excerpt_chars: int = 2000,
    ) -> None:
        self._policy = policy
        self._client = client or httpx.Client(timeout=timeout_seconds, follow_redirects=False)
        self._max_bytes = max_bytes
        self._max_excerpt_chars = max_excerpt_chars

    def fetch_excerpt(self, *, url: str) -> dict[str, Any]:
        """Возвращает очищенный фрагмент страницы или бросает `PageFetchError`."""
        chain = [url]
        current = url
        while True:
            decision = self._policy.check_redirect_chain(chain)
            if not decision.allowed:
                raise PageFetchError("URL_POLICY", decision.reason)
            try:
                with self._client.stream("GET", current, headers={"Accept": "text/html,text/plain"}) as response:
                    if response.status_code in _REDIRECT_CODES:
                        location = response.headers.get("location")
                        if not location:
                            raise PageFetchError("REDIRECT_WITHOUT_LOCATION")
                        current = urljoin(current, location)
                        chain.append(current)
                        continue
                    return self._read(response, final_url=current)
            except httpx.HTTPError as exc:
                raise PageFetchError("NETWORK_ERROR", str(exc)) from exc

    def _read(self, response: httpx.Response, *, final_url: str) -> dict[str, Any]:
        """Читает тело потоком с ограничением размера и очищает текст."""
        if response.status_code >= 400:
            raise PageFetchError("HTTP_ERROR", f"status={response.status_code}")
        content_type = response.headers.get("content-type", "").split(";")[0].strip().lower()
        if content_type not in _TEXT_TYPES:
            raise PageFetchError("UNSUPPORTED_CONTENT_TYPE", content_type)
        buffer = bytearray()
        truncated = False
        for chunk in response.iter_bytes():
            buffer.extend(chunk)
            if len(buffer) > self._max_bytes:
                del buffer[self._max_bytes :]
                truncated = True
                break
        text = bytes(buffer).decode(response.encoding or "utf-8", errors="replace")
        return {
            "url": final_url,
            "domain": (urlsplit(final_url).hostname or "").lower(),
            "content_type": content_type,
            "status_code": response.status_code,
            "truncated": truncated,
            "excerpt": sanitize_excerpt(text, max_chars=self._max_excerpt_chars),
        }
