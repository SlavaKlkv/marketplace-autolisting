"""Дополнительные тесты покрытия сервисов Этапа 2."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
import struct
from types import SimpleNamespace
from typing import Any, cast
from uuid import uuid4

import pytest

from app.config import Settings
from app.schemas.enums import ScanStatus
from app.services.ai_cache import AIResultCache
from app.services.clamav import ClamAVScanner
from app.services.http_client import close_http_clients, get_sync_http_client
from app.services.mime_sniff import sniff_format
from app.services.outbox import enqueue_outbox_event
from app.services.rate_limit import RedisRateLimiter
from app.services.s3 import S3StorageService


def test_ai_cache_scope_and_expiry() -> None:
    """Кеш отклоняет чужой scope и просроченные записи."""
    now = datetime.now(UTC)
    valid = SimpleNamespace(
        cache_key="k",
        access_scope="job:1",
        processing_job_id=None,
        is_valid=True,
        expires_at=now + timedelta(hours=1),
        payload={"ok": True},
    )
    expired = SimpleNamespace(
        cache_key="k2",
        access_scope="job:1",
        processing_job_id=None,
        is_valid=True,
        expires_at=now - timedelta(hours=1),
        payload={"ok": False},
    )

    class _Query:
        def __init__(self, entry: object | None) -> None:
            self._entry = entry

        def filter(self, *_a: object) -> _Query:
            return self

        def one_or_none(self) -> object | None:
            return self._entry

    class _Session:
        def __init__(self, entry: object | None) -> None:
            self._entry = entry
            self.added: list[object] = []

        def query(self, _model: object) -> _Query:
            return _Query(self._entry)

        def add(self, obj: object) -> None:
            self.added.append(obj)

        def flush(self) -> None:
            return None

    cache = AIResultCache(cast(Any, _Session(valid)))
    assert cache.get(cache_key="k", access_scope="job:1") == {"ok": True}
    assert cache.get(cache_key="k", access_scope="other") is None
    assert AIResultCache(cast(Any, _Session(expired))).get(cache_key="k2", access_scope="job:1") is None

    empty = cast(Any, _Session(None))
    created = AIResultCache(empty).put(
        cache_key="new",
        access_scope="job:1",
        model_id="m",
        prompt_fingerprint="p",
        input_fingerprint="i",
        payload={"v": 1},
    )
    assert created.cache_key == "new"
    assert empty.added


def test_http_client_singleton() -> None:
    """Долгоживущий sync-клиент переиспользуется."""
    close_http_clients()
    first = get_sync_http_client()
    second = get_sync_http_client()
    assert first is second
    close_http_clients()


def test_rate_limiter_allows_within_window() -> None:
    """Redis rate limiter пропускает запросы до порога."""

    class _Redis:
        def __init__(self) -> None:
            self.counts: dict[str, int] = {}

        def incr(self, key: str) -> int:
            self.counts[key] = self.counts.get(key, 0) + 1
            return self.counts[key]

        def expire(self, key: str, _seconds: int) -> None:
            return None

    limiter = RedisRateLimiter(Settings(), redis_client=cast(Any, _Redis()))
    assert limiter.allow("x", limit=2, window_seconds=60)
    assert limiter.allow("x", limit=2, window_seconds=60)
    assert not limiter.allow("x", limit=2, window_seconds=60)


def test_clamav_parses_ok_and_found(monkeypatch: pytest.MonkeyPatch) -> None:
    """INSTREAM ответы OK/FOUND мапятся в ScanStatus."""

    class _Sock:
        def __init__(self, response: bytes) -> None:
            self._response = response
            self._sent = b""

        def __enter__(self) -> _Sock:
            return self

        def __exit__(self, *_a: object) -> None:
            return None

        def sendall(self, data: bytes) -> None:
            self._sent += data

        def recv(self, _n: int) -> bytes:
            out = self._response
            self._response = b""
            return out

    scanner = ClamAVScanner(Settings(clamav_enabled=True, max_file_size_mib=10))
    monkeypatch.setattr(
        "socket.create_connection",
        lambda *_a, **_k: _Sock(b"stream: OK\0"),
    )
    assert scanner.scan_bytes(b"abc") == ScanStatus.CLEAN
    monkeypatch.setattr(
        "socket.create_connection",
        lambda *_a, **_k: _Sock(b"stream: Eicar-Test-Signature FOUND\0"),
    )
    assert scanner.scan_bytes(b"abc") == ScanStatus.INFECTED
    monkeypatch.setattr(
        "socket.create_connection",
        lambda *_a, **_k: _Sock(b"stream: Heuristics.Limits.Exceeded FOUND\0"),
    )
    assert scanner.scan_bytes(b"abc") == ScanStatus.SCAN_LIMIT_EXCEEDED


def test_clamav_retries_on_transport_error_and_recovers(monkeypatch: pytest.MonkeyPatch) -> None:
    """Обрыв связи с clamd (перезапуск) не даёт SCAN_ERROR, если следующая попытка успешна."""

    class _Sock:
        def __init__(self, response: bytes) -> None:
            self._response = response

        def __enter__(self) -> _Sock:
            return self

        def __exit__(self, *_a: object) -> None:
            return None

        def sendall(self, _data: bytes) -> None:
            return None

        def recv(self, _n: int) -> bytes:
            out = self._response
            self._response = b""
            return out

    attempts = {"n": 0}

    def _connect(*_a: object, **_k: object) -> object:
        attempts["n"] += 1
        if attempts["n"] == 1:
            raise ConnectionRefusedError("clamd restarting")
        return _Sock(b"stream: OK\0")

    monkeypatch.setattr("socket.create_connection", _connect)
    monkeypatch.setattr("app.services.clamav.time.sleep", lambda _s: None)
    scanner = ClamAVScanner(Settings(clamav_enabled=True, max_file_size_mib=10))
    assert scanner.scan_bytes(b"abc") == ScanStatus.CLEAN
    assert attempts["n"] == 2


def test_clamav_retries_on_empty_response_and_fails_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    """Пустой ответ clamd повторяется; после исчерпания попыток — fail-closed SCAN_ERROR."""

    class _EmptySock:
        def __enter__(self) -> _EmptySock:
            return self

        def __exit__(self, *_a: object) -> None:
            return None

        def sendall(self, _data: bytes) -> None:
            return None

        def recv(self, _n: int) -> bytes:
            return b""

    attempts = {"n": 0}

    def _connect(*_a: object, **_k: object) -> object:
        attempts["n"] += 1
        return _EmptySock()

    monkeypatch.setattr("socket.create_connection", _connect)
    monkeypatch.setattr("app.services.clamav.time.sleep", lambda _s: None)
    scanner = ClamAVScanner(Settings(clamav_enabled=True, max_file_size_mib=10))
    assert scanner.scan_bytes(b"abc") == ScanStatus.SCAN_ERROR
    assert attempts["n"] == 3


def test_mime_sniff_text_and_webp() -> None:
    """TXT/CSV и WEBP распознаются по правилам MVP."""
    assert sniff_format(b"hello", "text/plain")[0] == "TXT"
    webp = b"RIFF" + struct.pack("<I", 12) + b"WEBP" + b"xxxx"
    assert sniff_format(webp, "image/webp")[0] == "WEBP"


def test_outbox_creates_when_missing() -> None:
    """Новое outbox-событие создаётся при отсутствии ключа."""

    class _Query:
        def filter(self, *_a: object) -> _Query:
            return self

        def one_or_none(self) -> None:
            return None

    class _Session:
        def __init__(self) -> None:
            self.added: list[object] = []

        def query(self, _model: object) -> _Query:
            return _Query()

        def add(self, obj: object) -> None:
            self.added.append(obj)

        def flush(self) -> None:
            return None

    session = cast(Any, _Session())
    event = enqueue_outbox_event(
        session,
        event_type="document.ready_for_processing",
        idempotency_key="new-key",
        payload={"a": 1},
    )
    assert event.idempotency_key == "new-key"
    assert session.added


def test_s3_multipart_and_validate(monkeypatch: pytest.MonkeyPatch) -> None:
    """Multipart session и validate_quarantine_object с mock-клиентом."""

    class _Body:
        def read(self) -> bytes:
            return b"%PDF-1.4 mock"

    class _Client:
        def create_multipart_upload(self, **_kwargs: object) -> dict[str, str]:
            return {"UploadId": "u1"}

        def head_object(self, **_kwargs: object) -> dict[str, object]:
            return {"ContentLength": 14, "VersionId": "v1", "ETag": "e"}

        def get_object(self, **_kwargs: object) -> dict[str, object]:
            return {"Body": _Body()}

    settings = Settings(multipart_threshold_mib=5, max_file_size_mib=10)
    service = S3StorageService(settings, client=cast(Any, _Client()))
    session = service.create_upload_session(
        job_id=str(uuid4()),
        filename="a.pdf",
        content_type="application/pdf",
        size_bytes=6 * 1024 * 1024,
    )
    assert session.multipart is True
    assert session.upload_id == "u1"
    stored = service.validate_quarantine_object(key="quarantine/x", declared_mime="application/pdf")
    assert stored.version_id == "v1"
    assert stored.detected_format == "PDF"
