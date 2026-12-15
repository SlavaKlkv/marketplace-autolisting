"""HTTP-клиенты VLM-провайдеров: OpenRouter и Google Gemini API."""

from __future__ import annotations

import base64
import logging
import threading
from types import TracebackType
from typing import Any, Self

import httpx

from app.providers.usage import AIUsageInfo, extract_gemini_usage, extract_openrouter_usage
from app.providers.vlm.parsing import _build_extraction_prompt, parse_vlm_page_json

logger = logging.getLogger(__name__)


class OpenRouterVisionProvider:
    """Извлечение структурированных товаров со страниц каталога и изображений через OpenRouter VLM."""

    provider_name = "openrouter"

    def __init__(
        self,
        *,
        api_key: str,
        primary_model: str,
        fallback_model: str | None = None,
        url: str = "https://openrouter.ai/api/v1/chat/completions",
        timeout_seconds: float = 90.0,
        client: httpx.Client | None = None,
    ) -> None:
        self._api_key = api_key
        self._primary_model = primary_model
        self._fallback_model = fallback_model
        self._url = url
        self._owns_client = client is None
        self._client = client or httpx.Client(timeout=timeout_seconds)
        self.last_model_used: str | None = None
        self.last_usage: AIUsageInfo | None = None
        self._thread_local = threading.local()

    @property
    def last_image_regions(self) -> list[dict[str, Any]]:
        """Регионы изображений последнего VLM-вызова в текущем потоке."""
        return list(getattr(self._thread_local, "image_regions", []) or [])

    def close(self) -> None:
        """Закрывает внутренний HTTP-клиент, если он был создан самим провайдером."""
        if self._owns_client:
            self._client.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.close()

    def _call_model(
        self,
        *,
        model: str,
        data_url: str,
        filename: str | None,
        page_number: int | None,
        timeout_seconds: float | None = None,
    ) -> list[dict[str, Any]]:
        prompt = _build_extraction_prompt(filename, page_number)
        body = {
            "model": model,
            "temperature": 0.1,
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {"type": "image_url", "image_url": {"url": data_url}},
                    ],
                }
            ],
        }
        post_kwargs: dict[str, Any] = {
            "headers": {
                "Authorization": f"Bearer {self._api_key}",
                "Content-Type": "application/json",
            },
            "json": body,
        }
        if timeout_seconds is not None:
            post_kwargs["timeout"] = timeout_seconds
        response = self._client.post(self._url, **post_kwargs)
        try:
            response.raise_for_status()
        except httpx.HTTPStatusError as exc:
            detail = " ".join(exc.response.text.split())[:500]
            message = f"{exc}: {detail}" if detail else str(exc)
            raise httpx.HTTPStatusError(message, request=exc.request, response=exc.response) from exc
        data = response.json()
        self.last_usage = extract_openrouter_usage(data, provider=self.provider_name, model_id=model)
        try:
            content = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            logger.warning("Неожиданный ответ OpenRouter VLM (%s): %s", model, type(data).__name__)
            raise ValueError("Некорректный ответ OpenRouter VLM") from exc
        if not isinstance(content, str):
            raise ValueError("Контент ответа OpenRouter VLM должен быть строкой")
        cleaned, regions = parse_vlm_page_json(content, model=model)
        self._thread_local.image_regions = regions
        self.last_model_used = model
        return cleaned

    def extract_products_from_image(
        self,
        image_bytes: bytes,
        *,
        mime_type: str = "image/jpeg",
        filename: str | None = None,
        page_number: int | None = None,
        model_override: str | None = None,
        timeout_seconds: float | None = None,
    ) -> list[dict[str, Any]]:
        """Распознаёт товары на изображении; без model_override при сбое primary пробует fallback_model."""
        encoded = base64.b64encode(image_bytes).decode("ascii")
        data_url = f"data:{mime_type};base64,{encoded}"
        if model_override:
            models = [model_override]
        else:
            models = [self._primary_model]
            if self._fallback_model and self._fallback_model != self._primary_model:
                models.append(self._fallback_model)

        last_exc: Exception | None = None
        for idx, model in enumerate(models):
            try:
                return self._call_model(
                    model=model,
                    data_url=data_url,
                    filename=filename,
                    page_number=page_number,
                    timeout_seconds=timeout_seconds,
                )
            except Exception as exc:  # noqa: BLE001
                last_exc = exc
                if idx + 1 < len(models):
                    logger.warning("VLM %s завершилась ошибкой (%s), пробую fallback %s", model, exc, models[idx + 1])
        assert last_exc is not None
        raise last_exc


class GeminiVisionProvider:
    """Прямой VLM-провайдер через Google Gemini API (`generateContent`)."""

    provider_name = "gemini"

    def __init__(
        self,
        *,
        api_key: str,
        model: str = "gemini-4-hydrogen",
        base_url: str = "https://generativelanguage.googleapis.com/v1beta",
        timeout_seconds: float = 60.0,
        client: httpx.Client | None = None,
    ) -> None:
        self._api_key = api_key
        self._model = model
        self._base_url = base_url.rstrip("/")
        self._owns_client = client is None
        self._client = client or httpx.Client(timeout=timeout_seconds)
        self.last_model_used: str | None = None
        self.last_usage: AIUsageInfo | None = None
        self._thread_local = threading.local()

    @property
    def last_image_regions(self) -> list[dict[str, Any]]:
        """Регионы изображений последнего VLM-вызова в текущем потоке."""
        return list(getattr(self._thread_local, "image_regions", []) or [])

    def close(self) -> None:
        """Закрывает внутренний HTTP-клиент, если он был создан самим провайдером."""
        if self._owns_client:
            self._client.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.close()

    def extract_products_from_image(
        self,
        image_bytes: bytes,
        *,
        mime_type: str = "image/jpeg",
        filename: str | None = None,
        page_number: int | None = None,
        model_override: str | None = None,
        timeout_seconds: float | None = None,
    ) -> list[dict[str, Any]]:
        """Распознаёт товары на изображении через прямой вызов Gemini API."""
        model = model_override or self._model
        prompt = _build_extraction_prompt(filename, page_number)
        encoded = base64.b64encode(image_bytes).decode("ascii")
        body = {
            "contents": [
                {
                    "parts": [
                        {"text": prompt},
                        {"inline_data": {"mime_type": mime_type, "data": encoded}},
                    ]
                }
            ],
            "generationConfig": {
                "temperature": 0.1,
                "responseMimeType": "application/json",
            },
        }
        post_kwargs: dict[str, Any] = {
            "headers": {
                "x-goog-api-key": self._api_key,
                "Content-Type": "application/json",
            },
            "json": body,
        }
        if timeout_seconds is not None:
            post_kwargs["timeout"] = timeout_seconds
        response = self._client.post(
            f"{self._base_url}/models/{model}:generateContent",
            **post_kwargs,
        )
        response.raise_for_status()
        data = response.json()
        self.last_usage = extract_gemini_usage(data, provider=self.provider_name, model_id=model)
        try:
            parts = data["candidates"][0]["content"]["parts"]
        except (KeyError, IndexError, TypeError) as exc:
            logger.warning("Неожиданный ответ Gemini VLM (%s): %s", model, type(data).__name__)
            raise ValueError("Некорректный ответ Gemini VLM") from exc
        if not isinstance(parts, list):
            raise ValueError("Некорректный формат parts в ответе Gemini VLM")
        text = "".join(
            part.get("text", "") for part in parts if isinstance(part, dict) and isinstance(part.get("text"), str)
        ).strip()
        if not text:
            raise ValueError(f"Пустой ответ Gemini VLM ({model})")
        cleaned, regions = parse_vlm_page_json(text, model=model)
        self._thread_local.image_regions = regions
        self.last_model_used = model
        return cleaned
