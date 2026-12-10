"""Юнит-тесты текстового роутера (`GeminiChatProvider` и `ResilientTextRouter`)."""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest

from app.config import Settings
from app.providers.text_router import GeminiChatProvider, ResilientTextRouter
from app.services.job_pipeline.cards import build_text_provider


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


def test_resilient_text_router_probes_cooled_down_candidate_when_all_failed() -> None:
    """Если все кандидаты на cooldown, пробуется модель с минимальным остатком, иначе пробрасывается ошибка."""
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
    with pytest.raises(httpx.HTTPStatusError):
        router.generate_structured(prompt="p", schema_name="S", payload={})
    assert len(calls) == 1

    # Второй вызов при всех в cooldown всё равно делает одну fallback-попытку
    with pytest.raises(httpx.HTTPStatusError):
        router.generate_structured(prompt="p", schema_name="S", payload={})
    assert len(calls) == 2


def test_build_text_provider_respects_vlm_model_priority_with_gemini_only() -> None:
    """При наличии только GEMINI_API_KEY build_text_provider выбирает Gemini-модели из VLM_MODEL_PRIORITY."""
    settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        gemini_api_key="gem-key",
        openrouter_api_key="",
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
