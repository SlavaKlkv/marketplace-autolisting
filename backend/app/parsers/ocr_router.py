"""Маршрутизация OCR: native → Paddle (primary) → Docling (fallback only)."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
import hashlib
from typing import Any, Protocol

from app.schemas.enums import OcrEngine, OcrEngineMode

PADDLE_ENGINE_VERSION = "paddleocr-3.7.0-ppstructurev3-onnx"
DOCLING_ENGINE_VERSION = "docling+rapidocr-onnx"
NATIVE_ENGINE_VERSION = "native-text-layer"


@dataclass(frozen=True, slots=True)
class OcrAttempt:
    """Одна попытка OCR/native на странице."""

    engine: OcrEngine
    engine_version: str
    ok: bool
    text: str = ""
    reason: str | None = None
    error: str | None = None


@dataclass(frozen=True, slots=True)
class OcrIssueDraft:
    """Черновик ProcessingIssue при полном провале OCR."""

    code: str
    message: str
    severity: str = "ERROR"
    scope_type: str = "page"
    retryable: bool = True
    details: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class OcrPageOutcome:
    """Итог маршрутизации OCR для одной страницы."""

    status: str  # ok | failed
    engine: OcrEngine
    engine_version: str
    text: str
    cache_key: str
    escalated: bool
    attempts: tuple[OcrAttempt, ...]
    issue: OcrIssueDraft | None = None


class OcrEngineRunner(Protocol):
    """Контракт запуска конкретного OCR-движка (без тяжёлых импортов в роутере)."""

    name: OcrEngine
    version: str

    def run(self, *, page_ref: str, native_text: str) -> OcrAttempt:
        """Возвращает попытку OCR; исключения наружу не пробрасывает."""
        ...


def build_ocr_cache_key(
    *,
    page_content_fingerprint: str,
    engine: str | OcrEngine,
    engine_version: str,
) -> str:
    """Ключ OCRCacheEntry: fingerprint + engine + version (fallback не затирает primary)."""
    engine_name = engine.value if isinstance(engine, OcrEngine) else str(engine)
    raw = f"{page_content_fingerprint}|{engine_name}|{engine_version}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def text_is_usable(text: str, *, min_chars: int = 1) -> bool:
    """Проверяет, что OCR/native дал достаточно текста."""
    return len((text or "").strip()) >= min_chars


class OcrRouter:
    """Политика MVP: один primary (Paddle), Docling только как fallback при auto."""

    def __init__(
        self,
        *,
        mode: OcrEngineMode = OcrEngineMode.AUTO,
        native_char_threshold: int = 200,
        empty_ocr_min_chars: int = 1,
        paddle_version: str = PADDLE_ENGINE_VERSION,
        docling_version: str = DOCLING_ENGINE_VERSION,
    ) -> None:
        self.mode = mode
        self.native_char_threshold = native_char_threshold
        self.empty_ocr_min_chars = empty_ocr_min_chars
        self.paddle_version = paddle_version
        self.docling_version = docling_version

    def resolve_mode(self, profile_ocr_engine: OcrEngineMode | str | None) -> OcrEngineMode:
        """CatalogProfile перекрывает глобальный mode, если задан."""
        if profile_ocr_engine is None:
            return self.mode
        if isinstance(profile_ocr_engine, OcrEngineMode):
            return profile_ocr_engine
        return OcrEngineMode(str(profile_ocr_engine).strip().lower())

    def run_page(
        self,
        *,
        page_content_fingerprint: str,
        native_text: str = "",
        native_char_count: int | None = None,
        page_ref: str = "",
        profile_ocr_engine: OcrEngineMode | str | None = None,
        runners: Mapping[OcrEngine, OcrEngineRunner],
        expect_visual_content: bool = True,
    ) -> OcrPageOutcome:
        """Native skip → primary OCR → optional Docling fallback → ProcessingIssue draft."""
        mode = self.resolve_mode(profile_ocr_engine)
        chars = native_char_count if native_char_count is not None else len((native_text or "").strip())
        attempts: list[OcrAttempt] = []

        if chars >= self.native_char_threshold and text_is_usable(native_text, min_chars=self.empty_ocr_min_chars):
            attempt = OcrAttempt(
                engine=OcrEngine.NATIVE,
                engine_version=NATIVE_ENGINE_VERSION,
                ok=True,
                text=native_text,
                reason="native_text_layer",
            )
            attempts.append(attempt)
            return self._ok_outcome(
                attempt=attempt,
                page_content_fingerprint=page_content_fingerprint,
                escalated=False,
                attempts=attempts,
            )

        engine_order = self._engine_order(mode)
        escalated = False
        last_failure: OcrAttempt | None = None

        for index, engine in enumerate(engine_order):
            runner = runners.get(engine)
            if runner is None:
                attempt = OcrAttempt(
                    engine=engine,
                    engine_version=self._version_for(engine),
                    ok=False,
                    reason="runner_missing",
                    error=f"OCR runner for {engine.value} is not registered",
                )
                attempts.append(attempt)
                last_failure = attempt
                continue

            attempt = self._safe_run(runner, page_ref=page_ref, native_text=native_text)
            if attempt.ok and text_is_usable(attempt.text, min_chars=self.empty_ocr_min_chars):
                attempts.append(attempt)
                if index > 0:
                    escalated = True
                return self._ok_outcome(
                    attempt=attempt,
                    page_content_fingerprint=page_content_fingerprint,
                    escalated=escalated,
                    attempts=attempts,
                )

            if (
                attempt.ok
                and expect_visual_content
                and not text_is_usable(attempt.text, min_chars=self.empty_ocr_min_chars)
            ):
                attempt = OcrAttempt(
                    engine=attempt.engine,
                    engine_version=attempt.engine_version,
                    ok=False,
                    text=attempt.text,
                    reason="empty_ocr_text",
                    error="OCR returned empty text for page with expected visual content",
                )
            attempts.append(attempt)
            last_failure = attempt
            if index == 0 and mode == OcrEngineMode.AUTO and len(engine_order) > 1:
                escalated = True

        issue = OcrIssueDraft(
            code="OCR_ALL_ENGINES_FAILED",
            message="All OCR engines failed for page; independent areas continue",
            details={
                "page_ref": page_ref,
                "mode": mode.value,
                "attempts": [
                    {
                        "engine": item.engine.value,
                        "ok": item.ok,
                        "reason": item.reason,
                        "error": item.error,
                    }
                    for item in attempts
                ],
            },
        )
        failed_engine = last_failure.engine if last_failure else engine_order[0]
        failed_version = last_failure.engine_version if last_failure else self._version_for(failed_engine)
        return OcrPageOutcome(
            status="failed",
            engine=failed_engine,
            engine_version=failed_version,
            text="",
            cache_key=build_ocr_cache_key(
                page_content_fingerprint=page_content_fingerprint,
                engine=failed_engine,
                engine_version=failed_version,
            ),
            escalated=escalated,
            attempts=tuple(attempts),
            issue=issue,
        )

    def _engine_order(self, mode: OcrEngineMode) -> list[OcrEngine]:
        if mode == OcrEngineMode.PADDLE:
            return [OcrEngine.PADDLE]
        if mode == OcrEngineMode.DOCLING:
            return [OcrEngine.DOCLING]
        return [OcrEngine.PADDLE, OcrEngine.DOCLING]

    def _version_for(self, engine: OcrEngine) -> str:
        if engine == OcrEngine.PADDLE:
            return self.paddle_version
        if engine == OcrEngine.DOCLING:
            return self.docling_version
        return NATIVE_ENGINE_VERSION

    def _safe_run(self, runner: OcrEngineRunner, *, page_ref: str, native_text: str) -> OcrAttempt:
        try:
            return runner.run(page_ref=page_ref, native_text=native_text)
        except Exception as exc:  # noqa: BLE001 — изоляция страницы, как ProcessingIssue
            return OcrAttempt(
                engine=runner.name,
                engine_version=runner.version,
                ok=False,
                reason="exception",
                error=f"{type(exc).__name__}: {exc}",
            )

    def _ok_outcome(
        self,
        *,
        attempt: OcrAttempt,
        page_content_fingerprint: str,
        escalated: bool,
        attempts: list[OcrAttempt],
    ) -> OcrPageOutcome:
        return OcrPageOutcome(
            status="ok",
            engine=attempt.engine,
            engine_version=attempt.engine_version,
            text=attempt.text,
            cache_key=build_ocr_cache_key(
                page_content_fingerprint=page_content_fingerprint,
                engine=attempt.engine,
                engine_version=attempt.engine_version,
            ),
            escalated=escalated,
            attempts=tuple(attempts),
            issue=None,
        )


def callable_runner(
    engine: OcrEngine,
    engine_version: str,
    fn: Callable[..., str],
) -> OcrEngineRunner:
    """Адаптер тестового/простого callable к протоколу runner."""

    class _Runner:
        name = engine
        version = engine_version

        def run(self, *, page_ref: str, native_text: str) -> OcrAttempt:
            text = fn(page_ref=page_ref, native_text=native_text)
            return OcrAttempt(
                engine=engine,
                engine_version=engine_version,
                ok=True,
                text=text,
                reason="ok",
            )

    return _Runner()
