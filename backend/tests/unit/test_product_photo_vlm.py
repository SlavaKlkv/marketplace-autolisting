"""Фото товара: VLM по содержимому, без synthetic-карточек из photo.jpg."""

from __future__ import annotations

import json

from app.providers.vlm.parsing import _build_extraction_prompt, parse_vlm_page_json
from app.services.job_pipeline.persistence import (
    should_skip_filename_synthetic,
    synthetic_rows_from_pages,
)


def test_extraction_prompt_standalone_photo_ignores_generic_filename() -> None:
    prompt = _build_extraction_prompt("photo.jpg", None)
    assert "standalone product photograph" in prompt
    assert "file=photo.jpg" not in prompt
    assert "NEVER invent a product from filename" in prompt


def test_extraction_prompt_catalog_page_keeps_meaningful_filename() -> None:
    prompt = _build_extraction_prompt("QIXIN-2026-Catalog.pdf", 3)
    assert "standalone product photograph" not in prompt
    assert "file=QIXIN-2026-Catalog.pdf" in prompt
    assert "page=3" in prompt


def test_extraction_prompt_requires_3x4_photo_box() -> None:
    prompt = _build_extraction_prompt("QIXIN-2026-Catalog.pdf", 3)
    assert "3:4" in prompt
    assert "portrait" in prompt


def test_parse_vlm_promotes_visual_summary_when_products_empty() -> None:
    payload = json.dumps(
        {
            "products": [],
            "image_regions": [
                {
                    "box_2d": [50, 50, 900, 900],
                    "product_codes": [],
                    "role": "main",
                    "confidence": 0.9,
                    "visual_summary": "Black over-ear headphones",
                }
            ],
        }
    )
    products, regions = parse_vlm_page_json(payload, model="test-model")
    assert len(regions) == 1
    assert len(products) == 1
    assert products[0]["title"] == "Black over-ear headphones"


def test_extraction_prompt_extracts_text_only_product_pages() -> None:
    prompt = _build_extraction_prompt("de-DE.png", None)
    assert "even when it is described only by text" in prompt
    assert "does NOT require a photo" in prompt
    # Страховка от регрессии: прежняя жёсткая формулировка запрещала товары без фото.
    assert "Never turn text-only lines" not in prompt


def test_parse_vlm_product_without_title_builds_title_from_fields() -> None:
    payload = json.dumps(
        {
            "products": [
                {
                    "title": "",
                    "model_code": "TEST-LANG-06",
                    "price": "125.00",
                    "currency": "USD",
                    "dimensions": "600 x 400 x 500 mm",
                    "color": "weiß",
                }
            ],
            "image_regions": [],
        }
    )
    products, regions = parse_vlm_page_json(payload, model="test-model")
    assert regions == []
    assert len(products) == 1
    assert products[0]["title"] == "TEST-LANG-06 weiß 600 x 400 x 500 mm"
    assert products[0]["price"] == "125"


def test_parse_vlm_drops_product_without_title_and_fields() -> None:
    payload = json.dumps({"products": [{"title": "", "description": ""}], "image_regions": []})
    products, _ = parse_vlm_page_json(payload, model="test-model")
    assert products == []


def test_synthetic_skips_telegram_photo_jpg() -> None:
    blocks = [
        {
            "block_type": "image",
            "block_family": "media",
            "source_locator": "photo.jpg:image:0",
            "raw_content": "",
            "metadata": {},
        }
    ]
    assert should_skip_filename_synthetic(
        mime_type="image/jpeg",
        blocks=blocks,
        filename="photo.jpg",
    )
    assert synthetic_rows_from_pages(blocks, limit=10, filename="photo.jpg") == []


def test_synthetic_allows_meaningful_image_filename() -> None:
    blocks = [
        {
            "block_type": "image",
            "block_family": "media",
            "source_locator": "modern_chair.jpg:image:0",
            "raw_content": "",
            "metadata": {},
        }
    ]
    assert not should_skip_filename_synthetic(
        mime_type="image/jpeg",
        blocks=blocks,
        filename="modern_chair.jpg",
    )
    rows = synthetic_rows_from_pages(blocks, limit=10, filename="modern_chair.jpg")
    assert len(rows) == 1
    assert "modern chair" in rows[0]["title"].lower()


def test_synthetic_still_builds_scanned_pdf_pages() -> None:
    blocks = [
        {
            "block_type": "pdf_page",
            "block_family": "page",
            "source_locator": "page=1",
            "raw_content": "",
            "metadata": {"page_number": 1},
        }
    ]
    assert not should_skip_filename_synthetic(
        mime_type="application/pdf",
        blocks=blocks,
        filename="scan.pdf",
    )
    rows = synthetic_rows_from_pages(blocks, limit=10, filename="Brand-Catalog.pdf")
    assert len(rows) == 1
    assert "Brand Catalog" in rows[0]["title"] or "Brand" in rows[0]["brand"]
