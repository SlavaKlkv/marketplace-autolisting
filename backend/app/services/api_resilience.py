"""Защита входящего HTTP API от перегрузки: rate limiting, лимит in-flight и размера тела.

Реализовано как ASGI-мидлварь с тремя независимыми проверками, выполняемыми в порядке
дешевизны до вызова приложения:

1. **Размер тела** — `Content-Length` больше `API_MAX_BODY_BYTES` отклоняется `413` до чтения
   тела (multipart и большие JSON не попадают в память).
2. **Rate limiting** — фиксированное окно по клиенту (`X-Forwarded-For`/`X-Real-IP`/адрес
   соединения). Раздельные лимиты для обычных и «тяжёлых» операций (`uploads`, `bulk`,
   `regenerate`, `exports`, `marketplace`, `admin`), отдельная корзина для админ-запросов.
   Счётчик в Redis (общий для воркеров) с локальным фолбэком при недоступности Redis.
3. **Лимит in-flight** — не более `API_MAX_INFLIGHT_REQUESTS` одновременно обрабатываемых
   запросов (защита sync-пула SQLAlchemy и CPU от бурста); лишние получают `503`.

`/health` проверкам не подвергается: оркестратор должен видеть сервис под нагрузкой.
"""

from __future__ import annotations

import asyncio
import json
import time
from typing import Any

from starlette.types import ASGIApp, Receive, Scope, Send

from app.config import Settings
from app.logging_config import get_logger

logger = get_logger(__name__)

_ADMIN_HEADERS = frozenset({"x-admin-token", "x-admin-actor"})

# Живые экземпляры мидлвари: их Redis-соединения закрываются при shutdown приложения.
_live_instances: list[ApiResilienceMiddleware] = []


async def close_api_resilience() -> None:
    """Закрывает Redis-соединения всех созданных мидлварей (для lifespan/shutdown)."""
    for instance in list(_live_instances):
        await instance.close()


class _LocalWindowCounter:
    """In-process счётчик фиксированного окна — фолбэк при недоступном Redis."""

    def __init__(self, window_seconds: int) -> None:
        self._window = max(1, window_seconds)
        self._buckets: dict[str, tuple[int, int]] = {}

    def hit(self, key: str) -> tuple[int, int]:
        """Возвращает `(count, retry_after_seconds)` после инкремента ключа."""
        now = int(time.time())
        bucket = now // self._window
        current_bucket, count = self._buckets.get(key, (bucket, 0))
        if current_bucket != bucket:
            count = 0
        count += 1
        self._buckets[key] = (bucket, count)
        return count, self._window - (now % self._window)


class _RedisWindowCounter:
    """Счётчик фиксированного окна в Redis (общий для всех воркеров)."""

    def __init__(self, redis_url: str, window_seconds: int) -> None:
        import redis

        self._window = max(1, window_seconds)
        self._client: Any = redis.Redis.from_url(redis_url, decode_responses=True, socket_connect_timeout=1.5)
        self._client.ping()

    def hit(self, key: str) -> tuple[int, int]:
        """Возвращает `(count, retry_after_seconds)` через INCR + EXPIRE."""
        now = int(time.time())
        bucket = now // self._window
        redis_key = f"api_ratelimit:{key}:{bucket}"
        pipe = self._client.pipeline()
        pipe.incr(redis_key)
        pipe.expire(redis_key, self._window + 1)
        count = int(pipe.execute()[0])
        return count, self._window - (now % self._window)

    def close(self) -> None:
        """Закрывает соединение Redis."""
        try:
            self._client.close()
        except Exception:
            pass


def _is_heavy_path(path: str, heavy_substrings: list[str]) -> bool:
    """Определяет, относится ли путь к тяжёлым операциям по списку подстрок."""
    lowered = path.lower()
    return any(part in lowered for part in heavy_substrings)


def _client_ip(headers: dict[str, str], scope: Scope) -> str:
    """Клиентский IP: доверенным прокси-заголовкам приоритет, иначе адрес соединения."""
    forwarded = headers.get("x-forwarded-for", "").split(",")[0].strip()
    if forwarded:
        return forwarded
    real_ip = headers.get("x-real-ip", "").strip()
    if real_ip:
        return real_ip
    client = scope.get("client")
    return str(client[0]) if client else "unknown"


class ApiResilienceMiddleware:
    """ASGI-мидлварь: размер тела → rate limit → лимит in-flight → downstream."""

    def __init__(self, app: ASGIApp, settings: Settings) -> None:
        self._app = app
        self._settings = settings
        self._window = max(1, settings.api_rate_limit_window_seconds)
        self._limit_default = max(1, settings.api_rate_limit_default)
        self._limit_heavy = max(1, settings.api_rate_limit_heavy)
        self._max_body = max(1024, settings.api_max_body_bytes)
        # Пути загрузки медиа (raw body до max_file_size_mib) не режем общим 4 MiB-лимитом.
        self._body_exempt = settings.api_body_exempt_paths
        self._body_exempt_limit = max(1024, settings.max_file_size_mib * 1024 * 1024)
        self._max_inflight = max(1, settings.api_max_inflight_requests)
        self._heavy = settings.api_heavy_paths
        self._local = _LocalWindowCounter(self._window)
        self._counter: _RedisWindowCounter | None = None
        self._counter_unavailable = False
        self._redis_fallback_logged = False
        self._inflight = 0
        self._inflight_lock = asyncio.Lock()
        self._init_counter()
        _live_instances.append(self)

    def _init_counter(self) -> None:
        """Лениво подключает Redis; при отказе или недоступности остаётся локальный счётчик.

        Пропускается в `test`-окружении, чтобы unit-тесты не зависели от работающего Redis.
        """
        if self._settings.environment == "test":
            return
        if self._counter is not None or self._counter_unavailable:
            return
        redis_url = self._settings.redis_url.strip()
        if not redis_url:
            self._counter_unavailable = True
            return
        try:
            self._counter = _RedisWindowCounter(redis_url, self._window)
        except Exception:
            self._counter = None
            self._counter_unavailable = True

    def _hit(self, key: str) -> tuple[int, int]:
        """Инкремент счётчика с одноразовым фолбэком на локальный при отказе Redis."""
        self._init_counter()
        if self._counter is not None:
            try:
                return self._counter.hit(key)
            except Exception:
                self._counter = None
                self._counter_unavailable = True
                if not self._redis_fallback_logged:
                    self._redis_fallback_logged = True
                    logger.warning("api_rate_limit_redis_unavailable", fallback="local_counter")
        return self._local.hit(key)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Проверки только для HTTP; остальные ASGI-типы (websocket/lifespan) идут как есть."""
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return

        path: str = scope.get("path", "")
        if path == "/health":
            await self._app(scope, receive, send)
            return

        headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope.get("headers") or []}

        content_length_raw = headers.get("content-length")
        if content_length_raw:
            try:
                content_length = int(content_length_raw)
            except ValueError:
                content_length = 0
            body_limit = (
                self._body_exempt_limit if any(part in path.lower() for part in self._body_exempt) else self._max_body
            )
            if content_length > body_limit:
                await self._send_error(
                    send,
                    status_code=413,
                    code="PAYLOAD_TOO_LARGE",
                    category="UPLOAD_VALIDATION",
                    message=f"Размер тела запроса превышает {self._max_body} байт.",
                )
                return

        if self._settings.api_rate_limit_active:
            bucket_prefix = "admin" if _ADMIN_HEADERS.intersection(headers) else "api"
            heavy = _is_heavy_path(path, self._heavy)
            limit = self._limit_heavy if heavy else self._limit_default
            client = _client_ip(headers, scope)
            bucket = f"{bucket_prefix}:{'heavy' if heavy else 'std'}:{client}"
            count, retry_after = self._hit(bucket)
            if count > limit:
                logger.warning("api_rate_limit_exceeded", path=path, bucket=bucket, count=count, limit=limit)
                await self._send_error(
                    send,
                    status_code=429,
                    code="RATE_LIMITED",
                    category="RATE_LIMIT",
                    message="Слишком много запросов. Повторите попытку позже.",
                    extra_headers={"Retry-After": str(retry_after)},
                )
                return

        async with self._inflight_lock:
            if self._inflight >= self._max_inflight:
                logger.warning("api_inflight_limit_exceeded", path=path, max_inflight=self._max_inflight)
                await self._send_error(
                    send,
                    status_code=503,
                    code="SERVER_BUSY",
                    category="PROVIDER_UNAVAILABLE",
                    message="Сервер перегружен. Повторите попытку позже.",
                    extra_headers={"Retry-After": "1"},
                )
                return
            self._inflight += 1
        try:
            await self._app(scope, receive, send)
        finally:
            async with self._inflight_lock:
                self._inflight = max(0, self._inflight - 1)

    async def close(self) -> None:
        """Освобождает Redis-соединение (вызывается на shutdown приложения)."""
        if self._counter is not None:
            self._counter.close()
            self._counter = None
        if self in _live_instances:
            _live_instances.remove(self)

    @staticmethod
    async def _send_error(
        send: Send,
        *,
        status_code: int,
        code: str,
        category: str,
        message: str,
        extra_headers: dict[str, str] | None = None,
    ) -> None:
        """Отправляет единый JSON-ответ ошибки в формате `{"error": {...}}`."""
        payload = {
            "error": {
                "code": code,
                "category": category,
                "message": message,
                "retryable": status_code in {429, 503},
            }
        }
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers: list[tuple[bytes, bytes]] = [
            (b"content-type", b"application/json; charset=utf-8"),
            (b"content-length", str(len(body)).encode("latin-1")),
        ]
        for key, value in (extra_headers or {}).items():
            headers.append((key.lower().encode("latin-1"), value.encode("latin-1")))
        await send({"type": "http.response.start", "status": status_code, "headers": headers})
        await send({"type": "http.response.body", "body": body})
