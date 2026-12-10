"""VLM-провайдер на базе OpenRouter для извлечения товаров из сканов PDF и изображений."""

from __future__ import annotations

import base64
from collections.abc import Iterator, Sequence
import logging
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
        context_parts: list[str] = []
        if filename:
            context_parts.append(f"file={filename}")
        if page_number is not None:
            context_parts.append(f"page={page_number}")
        prompt = _EXTRACTION_PROMPT
        if context_parts:
            prompt = f"{prompt} Context: {', '.join(context_parts)}."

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
        parsed = _extract_json_object(content)
        raw_products = parsed.get("products")
        if not isinstance(raw_products, list):
            raise ValueError("Ответ VLM не содержит список products")
        cleaned: list[dict[str, Any]] = []
        for entry in raw_products:
            normalized = _clean_vlm_product(entry)
            if normalized is not None:
                cleaned.append(normalized)
        self.last_model_used = model
        return cleaned

    def extract_products_from_image(
        self,
        image_bytes: bytes,
        *,
        mime_type: str = "image/jpeg",
        filename: str | None = None,
        page_number: int | None = None,
    ) -> list[dict[str, Any]]:
        """Распознаёт товары на изображении; при сбое primary пробует fallback_model."""
        encoded = base64.b64encode(image_bytes).decode("ascii")
        data_url = f"data:{mime_type};base64,{encoded}"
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
