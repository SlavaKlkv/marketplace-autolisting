"""Тесты политики OCR: native skip, paddle OK, escalate, double-fail → issue."""

from __future__ import annotations

from collections.abc import Callable

from app.parsers.ocr_router import (
    DOCLING_ENGINE_VERSION,
    PADDLE_ENGINE_VERSION,
    OcrAttempt,
    OcrEngineRunner,
    OcrRouter,
    build_ocr_cache_key,
)
from app.schemas.enums import OcrEngine, OcrEngineMode


def callable_runner(
    engine: OcrEngine,
    engine_version: str,
    fn: Callable[..., str],
) -> OcrEngineRunner:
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


def test_ocr_cache_key_includes_engine_and_version() -> None:
    """Ключ кэша различает engine/version, чтобы fallback не затирал primary."""
    fp = "page-fp-1"
    paddle = build_ocr_cache_key(
        page_content_fingerprint=fp,
        engine=OcrEngine.PADDLE,
        engine_version=PADDLE_ENGINE_VERSION,
    )
    docling = build_ocr_cache_key(
        page_content_fingerprint=fp,
        engine=OcrEngine.DOCLING,
        engine_version=DOCLING_ENGINE_VERSION,
    )
    assert paddle != docling
    assert (
        build_ocr_cache_key(
            page_content_fingerprint=fp,
            engine=OcrEngine.PADDLE,
            engine_version=PADDLE_ENGINE_VERSION,
        )
        == paddle
    )


def test_native_text_skips_ocr_engines() -> None:
    """Достаточный text layer → native, runners не вызываются."""
    calls: list[str] = []

    def boom(**_: object) -> str:
        calls.append("called")
        raise AssertionError("OCR must not run for native skip")

    router = OcrRouter(native_char_threshold=200)
    native = "x" * 250
    outcome = router.run_page(
        page_content_fingerprint="fp-native",
        native_text=native,
        runners={
            OcrEngine.PADDLE: callable_runner(OcrEngine.PADDLE, PADDLE_ENGINE_VERSION, boom),
            OcrEngine.DOCLING: callable_runner(OcrEngine.DOCLING, DOCLING_ENGINE_VERSION, boom),
        },
    )
    assert outcome.status == "ok"
    assert outcome.engine == OcrEngine.NATIVE
    assert outcome.text == native
    assert outcome.escalated is False
    assert outcome.issue is None
    assert calls == []


def test_paddle_success_no_escalation() -> None:
    """Успешный Paddle в auto → без Docling."""
    calls: list[str] = []

    def paddle_ok(**_: object) -> str:
        calls.append("paddle")
        return "SKU-001 price 100"

    def docling_should_not_run(**_: object) -> str:
        calls.append("docling")
        return "should-not"

    router = OcrRouter(mode=OcrEngineMode.AUTO, native_char_threshold=200)
    outcome = router.run_page(
        page_content_fingerprint="fp-paddle",
        native_text="",
        runners={
            OcrEngine.PADDLE: callable_runner(OcrEngine.PADDLE, PADDLE_ENGINE_VERSION, paddle_ok),
            OcrEngine.DOCLING: callable_runner(OcrEngine.DOCLING, DOCLING_ENGINE_VERSION, docling_should_not_run),
        },
    )
    assert outcome.status == "ok"
    assert outcome.engine == OcrEngine.PADDLE
    assert outcome.escalated is False
    assert calls == ["paddle"]


def test_auto_escalates_paddle_fail_to_docling() -> None:
    """Paddle exception/empty → Docling fallback, escalated=True."""

    class FailingPaddle:
        name = OcrEngine.PADDLE
        version = PADDLE_ENGINE_VERSION

        def run(self, *, page_ref: str, native_text: str) -> OcrAttempt:
            raise RuntimeError("OOM simulated")

    def docling_ok(**_: object) -> str:
        return "recovered text from docling"

    router = OcrRouter(mode=OcrEngineMode.AUTO)
    outcome = router.run_page(
        page_content_fingerprint="fp-escalate",
        native_text="",
        page_ref="OCR-HO-015",
        runners={
            OcrEngine.PADDLE: FailingPaddle(),
            OcrEngine.DOCLING: callable_runner(OcrEngine.DOCLING, DOCLING_ENGINE_VERSION, docling_ok),
        },
    )
    assert outcome.status == "ok"
    assert outcome.engine == OcrEngine.DOCLING
    assert outcome.escalated is True
    assert outcome.text == "recovered text from docling"
    assert outcome.attempts[0].ok is False
    assert outcome.attempts[0].reason == "exception"


def test_double_fail_returns_processing_issue_draft() -> None:
    """Оба движка падают → failed + OCR_ALL_ENGINES_FAILED issue draft."""

    class AlwaysFail:
        def __init__(self, engine: OcrEngine, version: str) -> None:
            self.name = engine
            self.version = version

        def run(self, *, page_ref: str, native_text: str) -> OcrAttempt:
            return OcrAttempt(
                engine=self.name,
                engine_version=self.version,
                ok=False,
                reason="timeout",
                error="timed out",
            )

    router = OcrRouter(mode=OcrEngineMode.AUTO)
    outcome = router.run_page(
        page_content_fingerprint="fp-fail",
        native_text="",
        runners={
            OcrEngine.PADDLE: AlwaysFail(OcrEngine.PADDLE, PADDLE_ENGINE_VERSION),
            OcrEngine.DOCLING: AlwaysFail(OcrEngine.DOCLING, DOCLING_ENGINE_VERSION),
        },
    )
    assert outcome.status == "failed"
    assert outcome.issue is not None
    assert outcome.issue.code == "OCR_ALL_ENGINES_FAILED"
    assert outcome.issue.scope_type == "page"
    assert outcome.escalated is True
    assert len(outcome.attempts) == 2


def test_forced_paddle_mode_skips_docling_fallback() -> None:
    """mode=paddle не эскалирует на Docling."""

    class FailPaddle:
        name = OcrEngine.PADDLE
        version = PADDLE_ENGINE_VERSION

        def run(self, *, page_ref: str, native_text: str) -> OcrAttempt:
            raise RuntimeError("paddle down")

    calls: list[str] = []

    def docling_ok(**_: object) -> str:
        calls.append("docling")
        return "unused"

    router = OcrRouter(mode=OcrEngineMode.PADDLE)
    outcome = router.run_page(
        page_content_fingerprint="fp-forced",
        native_text="",
        profile_ocr_engine="paddle",
        runners={
            OcrEngine.PADDLE: FailPaddle(),
            OcrEngine.DOCLING: callable_runner(OcrEngine.DOCLING, DOCLING_ENGINE_VERSION, docling_ok),
        },
    )
    assert outcome.status == "failed"
    assert outcome.issue is not None
    assert calls == []
    assert all(item.engine == OcrEngine.PADDLE for item in outcome.attempts)


def test_profile_engine_overrides_settings() -> None:
    """CatalogProfile ocr.engine перекрывает глобальный mode."""
    router = OcrRouter(mode=OcrEngineMode.AUTO)
    assert router.resolve_mode("docling") == OcrEngineMode.DOCLING
    assert router.resolve_mode(None) == OcrEngineMode.AUTO
