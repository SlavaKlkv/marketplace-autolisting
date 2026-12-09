"""Текстовый LLM через OpenRouter Chat Completions (structured JSON)."""

from __future__ import annotations

import json
import logging
from typing import Any

import httpx

logger = logging.getLogger(__name__)


def _extract_json_object(content: str) -> dict[str, Any]:
    """Достаёт JSON-объект из ответа модели, в том числе из fenced markdown."""
    text = content.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        if lines and lines[0].strip().lower() == "json":
            lines = lines[1:]
        text = "\n".join(lines).strip()
    start = text.find("{")
    end = text.rfind("}")
    if start < 0 or end < start:
        raise ValueError("Ответ модели не содержит JSON-объект")
    raw: object = json.loads(text[start : end + 1])
    if not isinstance(raw, dict):
        raise ValueError("Ответ модели должен быть JSON-объектом")
    return raw


class OpenRouterChatProvider:
    """`ModelProvider` поверх OpenRouter chat/completions с JSON-ответом."""

    provider_name = "openrouter"

    def __init__(
        self,
        *,
        api_key: str,
        model: str,
        url: str = "https://openrouter.ai/api/v1/chat/completions",
        timeout_seconds: float = 60.0,
        client: httpx.Client | None = None,
    ) -> None:
        self._api_key = api_key
        self._model = model
        self._url = url
        self._client = client or httpx.Client(timeout=timeout_seconds)

    def generate_structured(self, *, prompt: str, schema_name: str, payload: dict[str, Any]) -> dict[str, Any]:
        """Запрашивает у модели JSON по схеме `schema_name` и возвращает распарсенный объект."""
        body = {
            "model": self._model,
            "temperature": 0.2,
            "messages": [
                {
                    "role": "system",
                    "content": (f"{prompt}\nОтветь одним JSON-объектом по схеме {schema_name} без пояснений."),
                },
                {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
            ],
            "response_format": {"type": "json_object"},
        }
        response = self._client.post(
            self._url,
            headers={
                "Authorization": f"Bearer {self._api_key}",
                "Content-Type": "application/json",
            },
            json=body,
        )
        response.raise_for_status()
        data = response.json()
        try:
            content = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            logger.warning("Неожиданный ответ OpenRouter: %s", type(data).__name__)
            raise ValueError("Некорректный ответ OpenRouter") from exc
        if not isinstance(content, str):
            raise ValueError("Контент ответа OpenRouter должен быть строкой")
        return _extract_json_object(content)
