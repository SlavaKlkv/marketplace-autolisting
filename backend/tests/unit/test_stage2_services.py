"""Unit-тесты S3/ClamAV/budget/outbox/Telegram initData Этапа 2."""

from __future__ import annotations

from decimal import Decimal
import hashlib
import hmac
from types import SimpleNamespace
from typing import Any, cast
from urllib.parse import urlencode
from uuid import uuid4

import pytest

from app.channels.telegram_adapter import TelegramAdapter
from app.config import Settings
from app.errors import AppError
from app.schemas.enums import ScanStatus
from app.services.ai_budget import AIBudgetService
from app.services.circuit_breaker import CircuitBreaker
from app.services.clamav import ClamAVScanner
from app.services.mime_sniff import sniff_format
from app.services.outbox import enqueue_outbox_event
from app.services.s3 import S3StorageService, UploadSessionInfo


def test_mime_sniff_pdf_and_reject_mismatch() -> None:
    """Сигнатура PDF принимается; несовместимый MIME отклоняется."""
    fmt, mime = sniff_format(b"%PDF-1.7...", "application/pdf")
    assert fmt == "PDF"
    assert mime == "application/pdf"
    with pytest.raises(AppError):
        sniff_format(b"%PDF-1.7...", "image/png")


def test_clamav_disabled_returns_clean() -> None:
    """При выключенном ClamAV возвращается CLEAN (тестовый/dev bypass)."""
    scanner = ClamAVScanner(Settings(clamav_enabled=False))
    assert scanner.scan_bytes(b"hello") == ScanStatus.CLEAN


def test_clamav_scan_limit_exceeded() -> None:
    """Превышение лимита потока даёт SCAN_LIMIT_EXCEEDED без сети."""
    scanner = ClamAVScanner(Settings(clamav_enabled=True, max_file_size_mib=1))
    assert scanner.scan_bytes(b"x" * (2 * 1024 * 1024)) == ScanStatus.SCAN_LIMIT_EXCEEDED


def test_clamav_parse_limit_reason_specific_messages() -> None:
    """Причина из Heuristics.Limits.Exceeded.* даёт конкретное сообщение, а не общее."""
    from app.services.clamav import rejection_message_for_scan

    result = ClamAVScanner._parse_response_detailed(b"stream: Heuristics.Limits.Exceeded.MaxFiles FOUND\0")
    assert result.status == ScanStatus.SCAN_LIMIT_EXCEEDED
    assert result.limit_reason == "MaxFiles"
    msg = rejection_message_for_scan(result.status, result.limit_reason)
    assert "объект" in msg and "изображен" in msg

    scan_size = ClamAVScanner._parse_response_detailed(b"stream: Heuristics.Limits.Exceeded.MaxScanSize FOUND\0")
    assert scan_size.limit_reason == "MaxScanSize"

    time_limit = ClamAVScanner._parse_response_detailed(b"stream: Heuristics.Limits.Exceeded.MaxScanTime FOUND\0")
    assert time_limit.limit_reason == "MaxScanTime"

    generic = ClamAVScanner._parse_response_detailed(b"stream: Heuristics.Limits.Exceeded FOUND\0")
    assert generic.limit_reason is None
    assert "превышен лимит" in rejection_message_for_scan(generic.status, generic.limit_reason)

    stream_size = ClamAVScanner._parse_response_detailed(b"INSTREAM SIZE LIMIT EXCEEDED\0")
    assert stream_size.limit_reason == "MaxFileSize"


def test_ai_budget_blocks_when_exceeded(monkeypatch: pytest.MonkeyPatch) -> None:
    """Исчерпание бюджета блокирует резервирование до вызова модели."""
    job_id = uuid4()
    job = SimpleNamespace(id=job_id, max_ai_budget=Decimal("1.00"))

    class _Session:
        def __init__(self) -> None:
            self.added: list[object] = []
            self._reserved = Decimal("0")

        def get(self, _model: object, _id: object) -> object:
            return job

        def execute(self, _stmt: object) -> object:
            return SimpleNamespace(scalar_one=lambda: self._reserved)

        def add(self, obj: object) -> None:
            self.added.append(obj)
            amount = getattr(obj, "reserved_amount", Decimal("0"))
            self._reserved += Decimal(str(amount))

        def flush(self) -> None:
            return None

        def rollback(self) -> None:
            return None

    session = cast(Any, _Session())
    service = AIBudgetService(session)
    service.reserve(
        processing_job_id=job_id,
        provider="test",
        model_id="m",
        operation="gen",
        amount=Decimal("0.8"),
        currency_code="USD",
    )
    with pytest.raises(AppError) as exc:
        service.reserve(
            processing_job_id=job_id,
            provider="test",
            model_id="m",
            operation="gen",
            amount=Decimal("0.5"),
            currency_code="USD",
        )
    assert exc.value.code == "AI_BUDGET_EXCEEDED"


def test_outbox_enqueue_is_idempotent() -> None:
    """Повторная запись с тем же idempotency_key не создаёт дубликат."""
    existing = SimpleNamespace(id=uuid4(), idempotency_key="k1")

    class _Query:
        def filter(self, *_args: object) -> _Query:
            return self

        def one_or_none(self) -> object:
            return existing

    class _Session:
        def query(self, _model: object) -> _Query:
            return _Query()

        def add(self, _obj: object) -> None:
            raise AssertionError("не должно создаваться новое событие")

        def flush(self) -> None:
            return None

    event = enqueue_outbox_event(
        _Session(),  # type: ignore[arg-type]
        event_type="document.ready_for_processing",
        idempotency_key="k1",
        payload={"a": 1},
    )
    assert event.id == existing.id


def test_s3_create_upload_session_presigned(monkeypatch: pytest.MonkeyPatch) -> None:
    """Для файлов ниже порога multipart выдаётся pre-signed PUT URL."""

    class _Client:
        def generate_presigned_url(self, *_args: object, **_kwargs: object) -> str:
            return "http://s3/put"

    settings = Settings(multipart_threshold_mib=100, max_file_size_mib=256)
    service = S3StorageService(settings, client=cast(Any, _Client()))
    info = service.create_upload_session(
        job_id=str(uuid4()),
        filename="a.pdf",
        content_type="application/pdf",
        size_bytes=1024,
    )
    assert isinstance(info, UploadSessionInfo)
    assert info.multipart is False
    assert info.upload_url == "http://s3/put"


def test_s3_presign_uses_public_endpoint(monkeypatch: pytest.MonkeyPatch) -> None:
    """Pre-sign подписывает публичный host, а не внутренний Docker DNS."""
    created: list[str | None] = []

    def fake_client(service_name: str, **kwargs: object) -> Any:
        assert service_name == "s3"
        created.append(cast(str | None, kwargs.get("endpoint_url")))

        class _Client:
            def generate_presigned_url(self, *_args: object, **_kwargs: object) -> str:
                return f"{kwargs.get('endpoint_url')}/presigned"

        return _Client()

    monkeypatch.setattr("app.services.s3.boto3.client", fake_client)
    settings = Settings(
        s3_endpoint_url="http://s3:9000",
        s3_public_endpoint_url="https://s3-dev-mp-autolisting.slvklkv.com",
        multipart_threshold_mib=100,
        max_file_size_mib=256,
    )
    service = S3StorageService(settings)
    assert created == ["http://s3:9000", "https://s3-dev-mp-autolisting.slvklkv.com"]
    info = service.create_upload_session(
        job_id=str(uuid4()),
        filename="a.pdf",
        content_type="application/pdf",
        size_bytes=1024,
    )
    assert info.upload_url.startswith("https://s3-dev-mp-autolisting.slvklkv.com/")


def test_circuit_breaker_opens() -> None:
    """Circuit breaker открывается после порога ошибок."""
    breaker = CircuitBreaker(failure_threshold=2, cooldown_seconds=60)
    assert breaker.allow()
    breaker.record_failure()
    breaker.record_failure()
    assert not breaker.allow()


def test_telegram_init_data_hmac() -> None:
    """HMAC-проверка initData принимает валидную подпись и отвергает битую."""
    token = "123456:ABC"
    adapter = TelegramAdapter(Settings(telegram_bot_token=token))
    payload = {"auth_date": "1", "query_id": "AA", "user": '{"id":1}'}
    check_string = "\n".join(f"{k}={v}" for k, v in sorted(payload.items()))
    secret = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
    digest = hmac.new(secret, check_string.encode(), hashlib.sha256).hexdigest()
    init_data = urlencode({**payload, "hash": digest})
    parsed = adapter.validate_init_data(init_data)
    assert parsed["user"]["id"] == 1
    with pytest.raises(AppError):
        adapter.validate_init_data(urlencode({**payload, "hash": "deadbeef"}))
