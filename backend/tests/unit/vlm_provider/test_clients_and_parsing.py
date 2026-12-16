"""Тесты VLM-клиентов (OpenRouter, Gemini), нормализации товаров и рендеринга PDF."""

from __future__ import annotations

import json
from typing import Any
from unittest.mock import MagicMock

import httpx
import pytest

from app.providers.vlm import (
    GeminiVisionProvider,
    OpenRouterVisionProvider,
    _clean_vlm_product,
    iter_pdf_pages_jpeg,
    render_pdf_pages_jpeg,
)
from tests.unit.vlm_provider.conftest import mock_httpx_client


def test_clean_vlm_product_filters_invalid_price_and_missing_title() -> None:
    """Пустой title отбрасывается, невалидная цена сбрасывается, валюта без цены удаляется."""
    assert _clean_vlm_product("not-a-dict") is None
    assert _clean_vlm_product({"title": "   ", "price": "10"}) is None
    cleaned = _clean_vlm_product(
        {
            "title": "  Modern Sofa ",
            "price": "по запросу",
            "currency": "usd",
            "brand": "QIXIN",
            "model_code": "null",
        }
    )
    assert cleaned == {"title": "Modern Sofa", "brand": "QIXIN"}

    priced = _clean_vlm_product({"title": "Desk", "price": "199.5", "currency": "usd"})
    assert priced == {"title": "Desk", "price": "199.5", "currency": "USD"}


def test_vlm_provider_extracts_and_falls_back_to_spare_model() -> None:
    """При ошибке primary_model провайдер автоматически пробует fallback_model."""
    models_called: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        model = body["model"]
        models_called.append(model)
        if model == "primary-vl":
            return httpx.Response(503, json={"error": "overloaded"})
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "products": [
                                        {
                                            "title": "Yellow Sofa",
                                            "brand": "QIXIN",
                                            "color": "Yellow",
                                            "price": "",
                                        },
                                        {"title": ""},
                                    ]
                                }
                            )
                        }
                    }
                ]
            },
        )

    provider = OpenRouterVisionProvider(
        api_key="test-key",
        primary_model="primary-vl",
        fallback_model="fallback-vl",
        client=mock_httpx_client(handler),
    )
    items = provider.extract_products_from_image(b"\xff\xd8\xff\xe0", filename="sofa.pdf", page_number=1)
    assert models_called == ["primary-vl", "fallback-vl"]
    assert provider.last_model_used == "fallback-vl"
    assert items == [{"title": "Yellow Sofa", "brand": "QIXIN", "color": "Yellow"}]


def test_openrouter_http_error_includes_response_body() -> None:
    """Текст ответа OpenRouter попадает в исключение, а не только код статуса."""

    def _reject(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(400, json={"error": {"message": "image not supported"}})

    provider = OpenRouterVisionProvider(
        api_key="test-key",
        primary_model="primary-vl",
        client=mock_httpx_client(_reject),
    )
    with pytest.raises(httpx.HTTPStatusError, match="image not supported"):
        provider.extract_products_from_image(b"\xff\xd8\xff\xe0")


def test_iter_pdf_pages_jpeg_streams_pages_and_respects_bounds() -> None:
    """Потоковый рендер отдаёт выбранные страницы по одной и пропускает несуществующие номера."""
    import pymupdf

    doc = pymupdf.open()
    for idx in range(3):
        page = doc.new_page()
        page.insert_text((72, 72), f"Page {idx + 1}")
    pdf_bytes = doc.tobytes()
    doc.close()

    gen = iter_pdf_pages_jpeg(pdf_bytes, page_numbers=[1, 99, 3], dpi=72, jpg_quality=60)
    first_page, first_bytes = next(gen)
    assert first_page == 1
    assert first_bytes.startswith(b"\xff\xd8")
    rest = list(gen)
    assert len(rest) == 1
    assert rest[0][0] == 3
    assert rest[0][1].startswith(b"\xff\xd8")

    rendered_dict = render_pdf_pages_jpeg(pdf_bytes, page_numbers=[2], dpi=72)
    assert list(rendered_dict.keys()) == [2]


def test_pdf_render_defaults_keep_small_text_readable() -> None:
    """Дефолтный рендер страниц для VLM — не ниже 150 DPI/88 JPEG: 100/75 терял мелкий текст."""
    import inspect

    from app.providers.vlm.pdf_render import iter_pdf_pages_jpeg, render_pdf_pages_jpeg

    for func in (iter_pdf_pages_jpeg, render_pdf_pages_jpeg):
        params = inspect.signature(func).parameters
        assert params["dpi"].default >= 150
        assert params["jpg_quality"].default >= 88


def test_vlm_provider_close_respects_external_client() -> None:
    """Контекстный менеджер закрывает только внутренний httpx.Client, не трогая внешний."""
    external = MagicMock(spec=httpx.Client)
    with OpenRouterVisionProvider(api_key="k", primary_model="m", client=external):
        pass
    external.close.assert_not_called()

    internal_provider = OpenRouterVisionProvider(api_key="k", primary_model="m")
    internal_client = MagicMock(spec=httpx.Client)
    internal_provider._client = internal_client
    with internal_provider:
        pass
    internal_client.close.assert_called_once()


def test_gemini_vision_provider_extracts_products_and_handles_errors() -> None:
    """GeminiVisionProvider отправляет inline_data, парсит JSON и отклоняет битые ответы."""
    captured: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["api_key"] = request.headers.get("x-goog-api-key")
        captured["body"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {
                                    "text": json.dumps(
                                        {"products": [{"title": "Oak Table", "price": "150", "currency": "eur"}]}
                                    )
                                }
                            ]
                        }
                    }
                ]
            },
        )

    with GeminiVisionProvider(
        api_key="gemini-key",
        model="gemini-4-hydrogen",
        client=mock_httpx_client(handler),
    ) as provider:
        items = provider.extract_products_from_image(b"\xff\xd8\xff\xe0", filename="cat.pdf", page_number=2)

    assert captured["url"].endswith("/models/gemini-4-hydrogen:generateContent")
    assert captured["api_key"] == "gemini-key"
    assert items == [{"title": "Oak Table", "price": "150", "currency": "EUR"}]
    assert provider.last_model_used == "gemini-4-hydrogen"

    bad_provider = GeminiVisionProvider(
        api_key="gemini-key",
        client=mock_httpx_client(lambda _req: httpx.Response(200, json={"candidates": []})),
    )
    try:
        bad_provider.extract_products_from_image(b"\xff\xd8\xff\xe0")
        raise AssertionError("Expected ValueError for empty candidates")
    except ValueError:
        pass


def test_parse_vlm_page_json_cleans_and_limits_ambiguities() -> None:
    """VLM-неоднозначности валидируются по 5 категориям, сортируются (blocking первыми) и режутся до 2."""
    from app.providers.vlm.parsing import parse_vlm_page_json

    raw = json.dumps(
        {
            "products": [
                {
                    "title": "620-80 Bathroom Cabinet",
                    "ambiguities": [
                        {
                            "category": "unknown_category",
                            "field": "title",
                            "question": "Игнорировать",
                            "severity": "blocking",
                        },
                        {
                            "category": "term_ambiguity",
                            "field": "description",
                            "question": "Столешница или раковина-столешница?",
                            "options": ["раковина-столешница", "столешница"],
                            "severity": "advisory",
                        },
                        {
                            "category": "visual_text_mismatch",
                            "field": "color",
                            "question": "На фото белый цвет, в тексте каменно-серый — что указать?",
                            "options": ["белый", "каменно-серый"],
                            "default_choice": "каменно-серый",
                            "severity": "blocking",
                        },
                        {
                            "category": "kit_boundary_unclear",
                            "field": "description",
                            "question": "Входит ли смеситель в комплект?",
                            "options": ["нет", "да"],
                            "severity": "advisory",
                        },
                    ],
                }
            ],
            "image_regions": [],
        }
    )
    products, _ = parse_vlm_page_json(raw, model="test-vlm")
    ambiguities = products[0]["ambiguities"]
    assert len(ambiguities) == 2
    assert ambiguities[0]["category"] == "visual_text_mismatch"
    assert ambiguities[0]["severity"] == "blocking"
    assert ambiguities[0]["default_choice"] == "каменно-серый"
    assert ambiguities[1]["category"] == "term_ambiguity"
    assert ambiguities[1]["default_choice"] == "раковина-столешница"
