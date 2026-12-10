"""Мультипровайдерный VLM-слой (Gemini API + OpenRouter) с авто-роутингом, cooldown и AIMD-троттлингом."""

from __future__ import annotations

import base64
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
import logging
import math
import threading
import time
from types import TracebackType
from typing import Any, Self

import httpx

from app.domain.normalization import normalize_currency, parse_decimal_amount
from app.providers.openrouter import _extract_json_object

logger = logging.getLogger(__name__)

_VLM_PRODUCT_FIELDS: tuple[str, ...] = (
    "title",
    "model_code",
    "source_product_code",
    "brand",
    "price",
    "currency",
    "description",
    "dimensions",
    "material",
    "color",
    "category",
)

_EXTRACTION_PROMPT = (
    "Extract all products visible on this catalog page or product image. "
    "Return ONLY a JSON object of shape: "
    '{"products": [{"title": "", "model_code": "", "source_product_code": "", '
    '"brand": "", "price": "", "currency": "", "description": "", '
    '"dimensions": "", "material": "", "color": "", "category": ""}]}. '
    "Rules: "
    '1) Include only real products actually shown on the page (if none, return {"products": []}). '
    '2) Leave any missing or unreadable field as empty string "" — NEVER invent prices, SKUs, or codes. '
    "3) Use concise descriptive titles in the source or English language."
)


def _build_extraction_prompt(filename: str | None, page_number: int | None) -> str:
    """Формирует промпт извлечения товаров с контекстом файла и страницы."""
    context_parts: list[str] = []
    if filename:
        context_parts.append(f"file={filename}")
    if page_number is not None:
        context_parts.append(f"page={page_number}")
    if not context_parts:
        return _EXTRACTION_PROMPT
    return f"{_EXTRACTION_PROMPT} Context: {', '.join(context_parts)}."


def _parse_vlm_products_json(content: str, *, model: str) -> list[dict[str, Any]]:
    """Разбирает JSON-ответ VLM и нормализует список товаров."""
    parsed = _extract_json_object(content)
    raw_products = parsed.get("products")
    if not isinstance(raw_products, list):
        raise ValueError(f"Ответ VLM ({model}) не содержит список products")
    cleaned: list[dict[str, Any]] = []
    for entry in raw_products:
        normalized = _clean_vlm_product(entry)
        if normalized is not None:
            cleaned.append(normalized)
    return cleaned


def _parse_retry_after(response: httpx.Response) -> float | None:
    """Извлекает числовую задержку из заголовка Retry-After, если он задан."""
    raw = response.headers.get("Retry-After")
    if not raw:
        return None
    try:
        seconds = float(raw.strip())
    except ValueError:
        return None
    return max(1.0, min(seconds, 120.0))


def _derive_openrouter_models_url(chat_completions_url: str) -> str:
    """Преобразует URL chat/completions OpenRouter в URL списка моделей."""
    stripped = chat_completions_url.rstrip("/")
    suffix = "/chat/completions"
    if stripped.endswith(suffix):
        return f"{stripped[: -len(suffix)]}/models"
    return f"{stripped}/models"


def iter_pdf_pages_jpeg(
    pdf_bytes: bytes,
    *,
    page_numbers: Sequence[int],
    dpi: int = 100,
    jpg_quality: int = 75,
) -> Iterator[tuple[int, bytes]]:
    """Потоково рендерит выбранные 1-based страницы PDF в JPEG через PyMuPDF без буферизации всего документа."""
    if not page_numbers:
        return
    import pymupdf

    document = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    try:
        for page_no in page_numbers:
            if page_no < 1 or page_no > document.page_count:
                continue
            try:
                page = document.load_page(page_no - 1)
                pixmap = page.get_pixmap(dpi=dpi)
                yield page_no, pixmap.tobytes("jpeg", jpg_quality=jpg_quality)
            except Exception as exc:  # noqa: BLE001
                logger.warning("Не удалось отрендерить страницу PDF %s: %s", page_no, exc)
    finally:
        document.close()


def render_pdf_pages_jpeg(
    pdf_bytes: bytes,
    *,
    page_numbers: Sequence[int],
    dpi: int = 100,
    jpg_quality: int = 75,
) -> dict[int, bytes]:
    """Рендерит выбранные 1-based страницы PDF в JPEG через PyMuPDF."""
    return dict(
        iter_pdf_pages_jpeg(
            pdf_bytes,
            page_numbers=page_numbers,
            dpi=dpi,
            jpg_quality=jpg_quality,
        )
    )


def _clean_vlm_product(raw: Any) -> dict[str, Any] | None:
    """Нормализует одну запись товара из VLM; без title запись отбрасывается."""
    if not isinstance(raw, dict):
        return None
    item: dict[str, Any] = {}
    for field in _VLM_PRODUCT_FIELDS:
        val = raw.get(field)
        if val is None:
            continue
        text = " ".join(str(val).split()).strip()
        if not text or text.lower() in {"null", "none", "n/a", "na", "-"}:
            continue
        item[field] = text

    if "title" not in item:
        return None

    if "price" in item:
        amount = parse_decimal_amount(item["price"])
        if amount is None or amount <= 0:
            item.pop("price", None)
        else:
            item["price"] = format(amount, "f")

    if "currency" in item:
        curr = normalize_currency(item["currency"])
        if curr is None:
            item.pop("currency", None)
        else:
            item["currency"] = curr

    # Если валюта без цены — не держим пустую цену с валютой, но если есть цена без валюты — оставляем
    if "currency" in item and "price" not in item:
        item.pop("currency", None)

    return item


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
            logger.warning("Неожиданный ответ OpenRouter VLM (%s): %s", model, type(data).__name__)
            raise ValueError("Некорректный ответ OpenRouter VLM") from exc
        if not isinstance(content, str):
            raise ValueError("Контент ответа OpenRouter VLM должен быть строкой")
        cleaned = _parse_vlm_products_json(content, model=model)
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
        response = self._client.post(
            f"{self._base_url}/models/{model}:generateContent",
            headers={
                "x-goog-api-key": self._api_key,
                "Content-Type": "application/json",
            },
            json=body,
        )
        response.raise_for_status()
        data = response.json()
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
        cleaned = _parse_vlm_products_json(text, model=model)
        self.last_model_used = model
        return cleaned


class OpenRouterFreeModelDiscovery:
    """Кэшированный поиск бесплатных vision-моделей OpenRouter через GET /models."""

    def __init__(
        self,
        *,
        api_key: str,
        models_url: str = "https://openrouter.ai/api/v1/models",
        cache_seconds: int = 900,
        timeout_seconds: float = 15.0,
        client: httpx.Client | None = None,
    ) -> None:
        self._api_key = api_key
        self._models_url = models_url
        self._cache_seconds = cache_seconds
        self._owns_client = client is None
        self._client = client or httpx.Client(timeout=timeout_seconds)
        self._lock = threading.Lock()
        self._cached_models: list[str] = []
        self._cached_at: float | None = None

    def close(self) -> None:
        """Закрывает внутренний HTTP-клиент при наличии."""
        if self._owns_client:
            self._client.close()

    @staticmethod
    def _is_free_vision_model(entry: Any) -> bool:
        if not isinstance(entry, dict):
            return False
        model_id = str(entry.get("id") or "").strip()
        if not model_id or model_id == "openrouter/free":
            return False
        arch = entry.get("architecture") or {}
        modalities = arch.get("input_modalities") or []
        if not isinstance(modalities, list) or "image" not in modalities:
            return False
        output_modalities = arch.get("output_modalities")
        if isinstance(output_modalities, list) and "text" not in output_modalities:
            return False
        pricing = entry.get("pricing") or {}
        prompt_price = str(pricing.get("prompt") or "").strip()
        completion_price = str(pricing.get("completion") or "").strip()
        return prompt_price in {"0", "0.0"} and completion_price in {"0", "0.0"}

    def list_free_vision_models(self, *, force_refresh: bool = False) -> list[str]:
        """Возвращает отфильтрованный список бесплатных vision-моделей с кэшированием по TTL."""
        now = time.monotonic()
        with self._lock:
            if not force_refresh and self._cached_at is not None and now - self._cached_at < self._cache_seconds:
                return list(self._cached_models)

            try:
                response = self._client.get(
                    self._models_url,
                    headers={"Authorization": f"Bearer {self._api_key}"},
                )
                response.raise_for_status()
                payload = response.json()
                raw_data = payload.get("data") or []
                discovered: list[str] = []
                seen: set[str] = set()
                for item in raw_data:
                    if not self._is_free_vision_model(item):
                        continue
                    model_id = str(item["id"]).strip()
                    if model_id not in seen:
                        seen.add(model_id)
                        discovered.append(model_id)
                self._cached_models = discovered
                self._cached_at = now
            except Exception as exc:  # noqa: BLE001
                logger.warning("Не удалось получить список VLM OpenRouter (%s): %s", self._models_url, exc)
            return list(self._cached_models)


class ModelCooldownTracker:
    """Потокобезопасный трекер временного охлаждения (cooldown) упавших моделей."""

    def __init__(
        self,
        *,
        cooldown_seconds: float = 30.0,
        timeout_cooldown_seconds: float = 90.0,
    ) -> None:
        self._cooldown_seconds = cooldown_seconds
        self._timeout_cooldown_seconds = timeout_cooldown_seconds
        self._lock = threading.Lock()
        self._until: dict[str, float] = {}

    def mark_failed(
        self,
        key: str,
        *,
        is_timeout: bool = False,
        retry_after: float | None = None,
    ) -> float:
        """Отправляет модель в cooldown и возвращает назначенную длительность в секундах."""
        if retry_after is not None:
            delay = retry_after
        elif is_timeout:
            delay = self._timeout_cooldown_seconds
        else:
            delay = self._cooldown_seconds
        now = time.monotonic()
        with self._lock:
            self._until[key] = max(self._until.get(key, 0.0), now + delay)
        return delay

    def mark_success(self, key: str) -> None:
        """Снимает cooldown с модели после успешного ответа."""
        with self._lock:
            self._until.pop(key, None)

    def remaining(self, key: str) -> float:
        """Возвращает оставшееся время cooldown в секундах (0, если модель готова)."""
        now = time.monotonic()
        with self._lock:
            deadline = self._until.get(key)
            if deadline is None:
                return 0.0
            left = deadline - now
            if left <= 0:
                self._until.pop(key, None)
                return 0.0
            return left

    def is_cooling_down(self, key: str) -> bool:
        """Проверяет, находится ли модель сейчас в cooldown."""
        return self.remaining(key) > 0.0


class AIMDThrottle:
    """Адаптивное управление параллельностью (AIMD): сужение после 429, рост после серии успехов."""

    def __init__(
        self,
        *,
        max_concurrency: int = 3,
        min_concurrency: int = 1,
        increase_after_successes: int = 5,
    ) -> None:
        self._max = max(1, max_concurrency)
        self._min = max(1, min(min_concurrency, self._max))
        self._increase_after = max(1, increase_after_successes)
        self._limit = float(self._max)
        self._success_streak = 0
        self._lock = threading.Lock()

    @property
    def current_limit(self) -> int:
        """Текущее целое ограничение параллельных запросов."""
        with self._lock:
            return max(self._min, math.floor(self._limit))

    def record_rate_limited(self) -> int:
        """Снижает лимит вдвое (не ниже минимума) при получении 429."""
        with self._lock:
            self._limit = max(float(self._min), self._limit * 0.5)
            self._success_streak = 0
            return max(self._min, math.floor(self._limit))

    def record_success(self) -> int:
        """Учитывает успех; после серии успехов повышает лимит на 1."""
        with self._lock:
            self._success_streak += 1
            if self._success_streak >= self._increase_after:
                self._limit = min(float(self._max), self._limit + 1.0)
                self._success_streak = 0
            return max(self._min, math.floor(self._limit))


@dataclass(frozen=True, slots=True)
class ModelCandidate:
    """Кандидат маршрутизации VLM."""

    provider: str
    model: str

    @property
    def key(self) -> str:
        return f"{self.provider}:{self.model}"


def parse_vlm_model_priority(raw: str) -> list[ModelCandidate]:
    """Разбирает строку приоритета формата `provider:model,...` в упорядоченный список кандидатов."""
    candidates: list[ModelCandidate] = []
    seen: set[str] = set()
    for token in raw.split(","):
        part = token.strip()
        if not part:
            continue
        if ":" in part:
            provider, model = part.split(":", 1)
            provider = provider.strip().lower()
            model = model.strip()
        else:
            provider, model = "openrouter", part
        if not model or provider not in {"gemini", "openrouter"}:
            continue
        candidate = ModelCandidate(provider=provider, model=model)
        if candidate.key not in seen:
            seen.add(candidate.key)
            candidates.append(candidate)
    return candidates


class ResilientVisionRouter:
    """Мультипровайдерный VLM-роутер (Gemini + OpenRouter + динамический free-подбор + cooldown + AIMD)."""

    def __init__(
        self,
        *,
        gemini_api_key: str = "",
        gemini_base_url: str = "https://generativelanguage.googleapis.com/v1beta",
        openrouter_api_key: str = "",
        openrouter_url: str = "https://openrouter.ai/api/v1/chat/completions",
        model_priority: str = "",
        discover_free: bool = True,
        auto_free_fallback: bool = True,
        models_cache_seconds: int = 900,
        timeout_seconds: float = 60.0,
        cooldown_seconds: float = 30.0,
        timeout_cooldown_seconds: float = 90.0,
        max_concurrency: int = 3,
        gemini_provider: GeminiVisionProvider | None = None,
        openrouter_provider: OpenRouterVisionProvider | None = None,
        discovery: OpenRouterFreeModelDiscovery | None = None,
    ) -> None:
        self._gemini_key = gemini_api_key.strip()
        self._openrouter_key = openrouter_api_key.strip()
        self._priority_candidates = parse_vlm_model_priority(model_priority)
        self._discover_free = discover_free
        self._auto_free_fallback = auto_free_fallback
        self._owns_gemini = gemini_provider is None and bool(self._gemini_key)
        self._owns_openrouter = openrouter_provider is None and bool(self._openrouter_key)
        self._owns_discovery = discovery is None and bool(self._openrouter_key) and discover_free

        self._gemini = gemini_provider or (
            GeminiVisionProvider(
                api_key=self._gemini_key,
                base_url=gemini_base_url,
                timeout_seconds=timeout_seconds,
            )
            if self._gemini_key
            else None
        )
        self._openrouter = openrouter_provider or (
            OpenRouterVisionProvider(
                api_key=self._openrouter_key,
                primary_model="openrouter/free",
                url=openrouter_url,
                timeout_seconds=timeout_seconds,
            )
            if self._openrouter_key
            else None
        )
        self._discovery = discovery or (
            OpenRouterFreeModelDiscovery(
                api_key=self._openrouter_key,
                models_url=_derive_openrouter_models_url(openrouter_url),
                cache_seconds=models_cache_seconds,
            )
            if self._openrouter_key and discover_free
            else None
        )
        self.cooldowns = ModelCooldownTracker(
            cooldown_seconds=cooldown_seconds,
            timeout_cooldown_seconds=timeout_cooldown_seconds,
        )
        self.throttle = AIMDThrottle(max_concurrency=max_concurrency)
        self.last_provider_used: str | None = None
        self.last_model_used: str | None = None
        self._state_lock = threading.Lock()

    @property
    def provider_name(self) -> str:
        """Возвращает имя последнего сработавшего провайдера либо доступного основного."""
        with self._state_lock:
            if self.last_provider_used:
                return self.last_provider_used
        if self._gemini is not None:
            return "gemini"
        return "openrouter"

    def close(self) -> None:
        """Освобождает внутренние HTTP-клиенты провайдеров и discovery."""
        if self._owns_gemini and self._gemini is not None:
            self._gemini.close()
        if self._owns_openrouter and self._openrouter is not None:
            self._openrouter.close()
        if self._owns_discovery and self._discovery is not None:
            self._discovery.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.close()

    def build_candidates(self) -> list[ModelCandidate]:
        """Собирает итоговый приоритетный список доступных моделей для текущего запроса."""
        candidates: list[ModelCandidate] = []
        seen: set[str] = set()

        def _append(provider: str, model: str) -> None:
            if provider == "gemini" and self._gemini is None:
                return
            if provider == "openrouter" and self._openrouter is None:
                return
            item = ModelCandidate(provider=provider, model=model)
            if item.key not in seen:
                seen.add(item.key)
                candidates.append(item)

        for item in self._priority_candidates:
            _append(item.provider, item.model)

        if self._discovery is not None:
            for model_id in self._discovery.list_free_vision_models():
                _append("openrouter", model_id)

        if self._auto_free_fallback:
            _append("openrouter", "openrouter/free")

        return candidates

    def _call_candidate(
        self,
        candidate: ModelCandidate,
        *,
        image_bytes: bytes,
        mime_type: str,
        filename: str | None,
        page_number: int | None,
    ) -> list[dict[str, Any]]:
        if candidate.provider == "gemini":
            assert self._gemini is not None
            return self._gemini.extract_products_from_image(
                image_bytes,
                mime_type=mime_type,
                filename=filename,
                page_number=page_number,
                model_override=candidate.model,
            )
        assert self._openrouter is not None
        return self._openrouter.extract_products_from_image(
            image_bytes,
            mime_type=mime_type,
            filename=filename,
            page_number=page_number,
            model_override=candidate.model,
        )

    def extract_products_from_image(
        self,
        image_bytes: bytes,
        *,
        mime_type: str = "image/jpeg",
        filename: str | None = None,
        page_number: int | None = None,
    ) -> list[dict[str, Any]]:
        """Пробует доступные модели по приоритету, пропуская охлаждаемые, до первого успешного ответа."""
        candidates = self.build_candidates()
        if not candidates:
            raise ValueError("Нет доступных VLM-провайдеров для обработки изображения")

        ready = [c for c in candidates if not self.cooldowns.is_cooling_down(c.key)]
        if ready:
            ordered = ready
        else:
            ordered = [min(candidates, key=lambda c: self.cooldowns.remaining(c.key))]

        last_exc: Exception | None = None
        for idx, candidate in enumerate(ordered):
            try:
                products = self._call_candidate(
                    candidate,
                    image_bytes=image_bytes,
                    mime_type=mime_type,
                    filename=filename,
                    page_number=page_number,
                )
                self.cooldowns.mark_success(candidate.key)
                self.throttle.record_success()
                with self._state_lock:
                    self.last_provider_used = candidate.provider
                    self.last_model_used = candidate.model
                return products
            except Exception as exc:  # noqa: BLE001
                last_exc = exc
                is_timeout = isinstance(exc, httpx.TimeoutException)
                retry_after: float | None = None
                if isinstance(exc, httpx.HTTPStatusError):
                    if exc.response.status_code == 429:
                        self.throttle.record_rate_limited()
                    retry_after = _parse_retry_after(exc.response)
                self.cooldowns.mark_failed(candidate.key, is_timeout=is_timeout, retry_after=retry_after)
                if idx + 1 < len(ordered):
                    logger.warning(
                        "VLM %s завершилась ошибкой (%s), пробую следующую модель %s",
                        candidate.key,
                        exc,
                        ordered[idx + 1].key,
                    )
        assert last_exc is not None
        raise last_exc
