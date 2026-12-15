"""Юнит-тесты текстового роутера (`GeminiChatProvider` и `ResilientTextRouter`)."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import json
import threading
import time
from typing import Any

import httpx
import pytest

from app.config import Settings
from app.providers.text_router import (
    GeminiChatProvider,
    ProviderCycleExhausted,
    ResilientTextRouter,
    _provider_request_slot,
)
from app.services.job_pipeline.cards import build_text_provider


def test_provider_request_limit_is_shared_between_threads() -> None:
    """Третий одновременный запрос ждёт освобождения одного из двух слотов Redis."""
    active = 0
    peak = 0
    entered = 0
    guard = threading.Lock()
    first_two = threading.Barrier(2)

    def request() -> None:
        nonlocal active, peak, entered
        with _provider_request_slot(Settings().redis_url):
            with guard:
                active += 1
                entered += 1
                peak = max(peak, active)
                is_first_pair = entered <= 2
            if is_first_pair:
                first_two.wait(timeout=5)
            time.sleep(0.1)
            with guard:
                active -= 1

    with ThreadPoolExecutor(max_workers=3) as executor:
        list(executor.map(lambda _: request(), range(3)))
    assert peak == 2


def test_gemini_chat_provider_formats_request_and_parses_json() -> None:
    """GeminiChatProvider шлёт generateContent с x-goog-api-key и достаёт JSON из parts."""
    captured: dict[str, Any] = {}

    def _handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["headers"] = dict(request.headers)
        captured["body"] = json.loads(request.content.decode("utf-8"))
        return httpx.Response(
            200,
            json={"candidates": [{"content": {"parts": [{"text": '```json\n{"title": "Ночник овальный"}\n```'}]}}]},
        )

    client = httpx.Client(transport=httpx.MockTransport(_handler))
    with GeminiChatProvider(api_key="gem-secret", model="gemini-4-hydrogen", client=client) as provider:
        result = provider.generate_structured(
            prompt="Сгенерируй заголовок",
            schema_name="GeneratedCardFields",
            payload={"facts": {"title": "Oval Night Light"}},
        )

    assert result == {"title": "Ночник овальный"}
    assert (
        captured["url"] == "https://generativelanguage.googleapis.com/v1beta/models/gemini-4-hydrogen:generateContent"
    )
    assert captured["headers"]["x-goog-api-key"] == "gem-secret"
    assert captured["body"]["generationConfig"]["responseMimeType"] == "application/json"


def test_resilient_text_router_follows_priority_and_falls_back_on_http_errors() -> None:
    """Роутер соблюдает порядок VLM_MODEL_PRIORITY, ставит сбойные модели на cooldown и откатывается дальше."""
    calls: list[str] = []

    def _handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "generativelanguage.googleapis.com" in url:
            model = url.split("/models/")[1].split(":")[0]
            calls.append(f"gemini:{model}")
            if model == "gemini-4-hydrogen":
                return httpx.Response(429, request=request, json={"error": "rate limit"})
            return httpx.Response(
                200,
                json={"candidates": [{"content": {"parts": [{"text": '{"title": "Ночник Gemini"}'}]}}]},
            )
        body = json.loads(request.content.decode("utf-8"))
        model = body["model"]
        calls.append(f"openrouter:{model}")
        return httpx.Response(402, request=request, json={"error": "payment required"})

    client = httpx.Client(transport=httpx.MockTransport(_handler))
    router = ResilientTextRouter(
        gemini_api_key="gem-key",
        openrouter_api_key="or-key",
        model_priority=(
            "gemini:gemini-4-hydrogen,openrouter:nvidia/nemotron-3.5-super-vl:free,gemini:gemini-3.8-flash"
        ),
        openrouter_fallback_model="nvidia/nemotron-3-nano-omni-30b-a3b-reasoning:free",
        cooldown_seconds=60.0,
        client=client,
    )

    first = router.generate_structured(prompt="p", schema_name="S", payload={"x": 1})
    assert first == {"title": "Ночник Gemini"}
    assert calls == [
        "gemini:gemini-4-hydrogen",
        "openrouter:nvidia/nemotron-3.5-super-vl:free",
        "gemini:gemini-3.8-flash",
    ]
    assert router.last_provider_used == "gemini"
    assert router.last_model_used == "gemini-3.8-flash"

    # Повторный запрос сразу идёт в здоровую модель gemini-3.8-flash (первые две на cooldown)
    calls.clear()
    second = router.generate_structured(prompt="p", schema_name="S", payload={"x": 2})
    assert second == {"title": "Ночник Gemini"}
    assert calls == ["gemini:gemini-3.8-flash"]


def test_resilient_text_router_stops_when_all_candidates_failed() -> None:
    """После исчерпания моделей роутер не повторяет запрос без решения пользователя."""
    calls: list[str] = []

    def _handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        return httpx.Response(402, request=request, json={"error": "payment required"})

    client = httpx.Client(transport=httpx.MockTransport(_handler))
    router = ResilientTextRouter(
        openrouter_api_key="or-key",
        model_priority="openrouter:model-a",
        cooldown_seconds=60.0,
        client=client,
    )
    with pytest.raises(ProviderCycleExhausted):
        router.generate_structured(prompt="p", schema_name="S", payload={})
    assert len(calls) == 1

    # Модели на cooldown: новый автоматический запрос не отправляется.
    with pytest.raises(ProviderCycleExhausted):
        router.generate_structured(prompt="p", schema_name="S", payload={})
    assert len(calls) == 1


def test_build_text_provider_respects_vlm_model_priority_with_gemini_only() -> None:
    """При наличии только GEMINI_API_KEY build_text_provider выбирает Gemini-модели из VLM_MODEL_PRIORITY."""
    settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        gemini_api_key="gem-key",
        openrouter_api_key="",
        text_model_priority="",
        vlm_model_priority="gemini:gemini-4-hydrogen,openrouter:foo,gemini:gemini-3.8-flash",
    )
    provider = build_text_provider(settings)
    assert isinstance(provider, ResilientTextRouter)
    assert [(c.provider, c.model) for c in provider.build_candidates()] == [
        ("gemini", "gemini-4-hydrogen"),
        ("gemini", "gemini-3.8-flash"),
    ]

    empty_settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        gemini_api_key="",
        openrouter_api_key="",
    )
    assert build_text_provider(empty_settings) is None


def test_build_text_provider_prefers_text_model_priority_and_falls_back_to_vlm() -> None:
    """build_text_provider использует TEXT_MODEL_PRIORITY, а при пустом значении откатывается на VLM_MODEL_PRIORITY."""
    settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        gemini_api_key="gem-key",
        openrouter_api_key="or-key",
        text_model_priority="openrouter:text-primary:free,gemini:gemini-3.8-flash",
        vlm_model_priority="gemini:gemini-4-hydrogen",
        openrouter_text_model="",
        openrouter_discover_free=False,
        openrouter_auto_free_fallback=False,
    )
    provider = build_text_provider(settings)
    assert isinstance(provider, ResilientTextRouter)
    assert [(c.provider, c.model) for c in provider.build_candidates()] == [
        ("openrouter", "text-primary:free"),
        ("gemini", "gemini-3.8-flash"),
    ]


def test_text_router_supports_discover_free_and_auto_free_fallback() -> None:
    """ResilientTextRouter поддерживает общий free-discovery (включая текстовые модели) и openrouter/free fallback."""

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path.endswith("/models")
        return httpx.Response(
            200,
            json={
                "data": [
                    {
                        "id": "nvidia/nemotron-3-ultra:free",
                        "architecture": {"input_modalities": ["text"], "output_modalities": ["text"]},
                        "pricing": {"prompt": "0", "completion": "0"},
                    },
                    {
                        "id": "paid/model",
                        "architecture": {"input_modalities": ["text"], "output_modalities": ["text"]},
                        "pricing": {"prompt": "0.0001", "completion": "0.0002"},
                    },
                ]
            },
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))
    router = ResilientTextRouter(
        openrouter_api_key="or-key",
        model_priority="openrouter:explicit-model:free",
        discover_free=True,
        auto_free_fallback=True,
        client=client,
    )
    assert [(c.provider, c.model) for c in router.build_candidates()] == [
        ("openrouter", "explicit-model:free"),
        ("openrouter", "nvidia/nemotron-3-ultra:free"),
        ("openrouter", "openrouter/free"),
    ]
    router.close()
    client.close()


def test_text_router_heavy_tier_skips_free_models_and_reactive_escalation() -> None:
    """В heavy сначала идут платные, а :free — fallback в конце; при реактивной эскалации :free больше не вызываются."""
    router_heavy = ResilientTextRouter(
        openrouter_api_key="or-key",
        model_priority="openrouter:free-a:free,openrouter:free-b:free,openrouter:paid-a",
        default_tier="heavy",
    )
    assert [(c.provider, c.model) for c in router_heavy.build_candidates()] == [
        ("openrouter", "paid-a"),
        ("openrouter", "free-a:free"),
        ("openrouter", "free-b:free"),
    ]

    calls: list[str] = []

    class _FakeOR:
        def __init__(self, *, model: str, **_kwargs: Any) -> None:
            self._model = model

        def generate_structured(self, **_kwargs: Any) -> dict[str, Any]:
            calls.append(self._model)
            if self._model == "free-a:free":
                raise ValueError("broken json")
            return {"ok": True}

    router_std = ResilientTextRouter(
        openrouter_api_key="or-key",
        model_priority="openrouter:free-a:free,openrouter:free-b:free,openrouter:paid-a",
        openrouter_cls=_FakeOR,
        request_limit_redis_url=None,
    )
    assert router_std.generate_structured(prompt="p", schema_name="S", payload={}) == {"ok": True}
    # free-b:free пропущена: после сломанного JSON от free-a:free сразу эскалировали в paid-a.
    assert calls == ["free-a:free", "paid-a"]


def test_text_router_does_not_retry_failed_free_on_next_call() -> None:
    """Упавшая free не возвращается в цикл (нет half-open) — следующий вызов идёт к paid."""
    calls: list[str] = []

    class _FakeOR:
        def __init__(self, *, model: str, **_kwargs: Any) -> None:
            self._model = model

        def generate_structured(self, **_kwargs: Any) -> dict[str, Any]:
            calls.append(self._model)
            if self._model.endswith(":free"):
                raise httpx.HTTPStatusError(
                    "429",
                    request=httpx.Request("POST", "https://openrouter.ai/api/v1/chat/completions"),
                    response=httpx.Response(429, request=httpx.Request("POST", "https://example.test")),
                )
            return {"title": "ok"}

    router = ResilientTextRouter(
        openrouter_api_key="or-key",
        model_priority="openrouter:free-a:free,openrouter:free-b:free,openrouter:paid-a",
        openrouter_cls=_FakeOR,
        request_limit_redis_url=None,
        cooldown_seconds=0.01,
    )
    first = router.generate_structured(prompt="p", schema_name="S", payload={})
    assert first == {"title": "ok"}
    assert calls == ["free-a:free", "free-b:free", "paid-a"]

    calls.clear()
    time.sleep(0.02)  # cooldown free истёк бы — но half-open для free запрещён
    second = router.generate_structured(prompt="p", schema_name="S", payload={})
    assert second == {"title": "ok"}
    assert calls == ["paid-a"]


def test_text_router_keeps_priority_then_discover_then_auto_free() -> None:
    """Порядок: TEXT_MODEL_PRIORITY как есть, затем discovery (cap), затем openrouter/free."""

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path.endswith("/models")
        return httpx.Response(
            200,
            json={
                "data": [
                    {
                        "id": "vendor/a:free",
                        "architecture": {"input_modalities": ["text"], "output_modalities": ["text"]},
                        "pricing": {"prompt": "0", "completion": "0"},
                    },
                    {
                        "id": "vendor/b:free",
                        "architecture": {"input_modalities": ["text"], "output_modalities": ["text"]},
                        "pricing": {"prompt": "0", "completion": "0"},
                    },
                    {
                        "id": "vendor/c:free",
                        "architecture": {"input_modalities": ["text"], "output_modalities": ["text"]},
                        "pricing": {"prompt": "0", "completion": "0"},
                    },
                    {
                        "id": "vendor/d:free",
                        "architecture": {"input_modalities": ["text"], "output_modalities": ["text"]},
                        "pricing": {"prompt": "0", "completion": "0"},
                    },
                    {
                        "id": "explicit:free",
                        "architecture": {"input_modalities": ["text"], "output_modalities": ["text"]},
                        "pricing": {"prompt": "0", "completion": "0"},
                    },
                ]
            },
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))
    router = ResilientTextRouter(
        openrouter_api_key="or-key",
        model_priority="openrouter:explicit:free,openrouter:paid-a",
        discover_free=True,
        discover_free_limit=3,
        auto_free_fallback=True,
        auto_free_attempts=1,
        client=client,
    )
    assert [(c.provider, c.model) for c in router.build_candidates()] == [
        ("openrouter", "explicit:free"),
        ("openrouter", "paid-a"),
        ("openrouter", "vendor/a:free"),
        ("openrouter", "vendor/b:free"),
        ("openrouter", "vendor/c:free"),
        ("openrouter", "openrouter/free"),
    ]
    router.close()
    client.close()


def test_text_router_does_not_restart_after_full_failed_pass() -> None:
    """После полного прохода с ошибками следующий вызов не начинает цикл заново."""

    class _FakeOR:
        def __init__(self, *, model: str, **_kwargs: Any) -> None:
            self._model = model

        def generate_structured(self, **_kwargs: Any) -> dict[str, Any]:
            raise httpx.HTTPStatusError(
                "429",
                request=httpx.Request("POST", "https://openrouter.ai/api/v1/chat/completions"),
                response=httpx.Response(429, request=httpx.Request("POST", "https://example.test")),
            )

    router = ResilientTextRouter(
        openrouter_api_key="or-key",
        model_priority="openrouter:free-a:free,openrouter:paid-a",
        openrouter_cls=_FakeOR,
        request_limit_redis_url=None,
        auto_free_fallback=False,
    )
    with pytest.raises(ProviderCycleExhausted):
        router.generate_structured(prompt="p", schema_name="S", payload={})
    with pytest.raises(ProviderCycleExhausted, match="уже исчерпаны"):
        router.generate_structured(prompt="p", schema_name="S", payload={})


def test_text_router_drops_auto_free_after_failed_attempts() -> None:
    """openrouter/free исчезает из кандидатов после исчерпания auto_free_attempts."""
    calls: list[str] = []

    class _FlakyOR:
        def __init__(self, *, model: str, **_kwargs: Any) -> None:
            self._model = model

        def generate_structured(self, **_kwargs: Any) -> dict[str, Any]:
            calls.append(self._model)
            raise httpx.HTTPStatusError(
                "429",
                request=httpx.Request("POST", "https://openrouter.ai/api/v1/chat/completions"),
                response=httpx.Response(429, request=httpx.Request("POST", "https://example.test")),
            )

    router = ResilientTextRouter(
        openrouter_api_key="or-key",
        model_priority="openrouter:paid-a",
        openrouter_cls=_FlakyOR,
        request_limit_redis_url=None,
        auto_free_fallback=True,
        auto_free_attempts=1,
        discover_free=False,
    )
    with pytest.raises(ProviderCycleExhausted):
        router.generate_structured(prompt="p", schema_name="S", payload={})
    assert calls == ["paid-a", "openrouter/free"]
    assert all(c.model != "openrouter/free" for c in router.build_candidates())
