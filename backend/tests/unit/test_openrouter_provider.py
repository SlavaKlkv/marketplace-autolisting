"""Парсинг JSON-ответов OpenRouter Chat Completions."""

from __future__ import annotations

import json

import httpx
import pytest

from app.providers.openrouter import OpenRouterChatProvider, _extract_json_object


def test_extract_json_object_from_fenced_markdown() -> None:
    raw = '```json\n{"title": "Кресло", "used_facts": ["title"]}\n```'
    assert _extract_json_object(raw)["title"] == "Кресло"


def test_openrouter_generate_structured_parses_choices(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["body"] = json.loads(request.content.decode())
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {"title": "Кресло Comfort", "used_facts": ["title"]},
                                ensure_ascii=False,
                            )
                        }
                    }
                ]
            },
        )

    transport = httpx.MockTransport(handler)
    client = httpx.Client(transport=transport)
    provider = OpenRouterChatProvider(
        api_key="test-key",
        model="openai/gpt-4o-mini",
        url="https://openrouter.ai/api/v1/chat/completions",
        client=client,
    )
    result = provider.generate_structured(
        prompt="Сгенерируй поля",
        schema_name="GeneratedCardFields",
        payload={"fields": ["title"]},
    )
    assert result["title"] == "Кресло Comfort"
    assert captured["url"] == "https://openrouter.ai/api/v1/chat/completions"
    body = captured["body"]
    assert isinstance(body, dict)
    assert body["model"] == "openai/gpt-4o-mini"
    assert body["response_format"] == {"type": "json_object"}
