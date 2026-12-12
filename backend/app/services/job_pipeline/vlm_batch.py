"""Пакетное и параллельное выполнение VLM-вызовов с учётом AIMD-лимита."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from typing import Any, Literal

from app.config import Settings

VlmTarget = tuple[int | None, bytes, str, str]
VlmOutcome = tuple[int | None, str, list[dict[str, Any]] | None, Exception | None]


def effective_batch_limit(vlm: Any, settings: Settings, *, sequential_only: bool) -> int:
    """Определяет размер следующего батча страниц с учётом режима тестов и AIMD."""
    if sequential_only or settings.vlm_concurrency <= 1:
        return 1
    throttle = getattr(vlm, "throttle", None)
    if throttle is not None:
        return max(1, min(settings.vlm_concurrency, int(throttle.current_limit)))
    return max(1, settings.vlm_concurrency)


def execute_vlm_batch(
    vlm: Any,
    batch: list[VlmTarget],
    *,
    filename: str,
    tier: Literal["standard", "heavy"] = "standard",
) -> list[VlmOutcome]:
    """Выполняет HTTP-вызовы VLM для батча (параллельно при размере > 1)."""
    extra_kwargs: dict[str, Any] = {"tier": tier} if tier == "heavy" else {}
    if len(batch) == 1:
        page_no, img_bytes, mime, locator = batch[0]
        try:
            products = vlm.extract_products_from_image(
                img_bytes,
                mime_type=mime,
                filename=filename,
                page_number=page_no,
                **extra_kwargs,
            )
            return [(page_no, locator, products, None)]
        except Exception as exc:  # noqa: BLE001
            return [(page_no, locator, None, exc)]

    results: list[VlmOutcome] = []
    with ThreadPoolExecutor(max_workers=len(batch)) as pool:
        futures = [
            (
                page_no,
                locator,
                pool.submit(
                    vlm.extract_products_from_image,
                    img_bytes,
                    mime_type=mime,
                    filename=filename,
                    page_number=page_no,
                    **extra_kwargs,
                ),
            )
            for page_no, img_bytes, mime, locator in batch
        ]
        for page_no, locator, fut in futures:
            try:
                results.append((page_no, locator, fut.result(), None))
            except Exception as exc:  # noqa: BLE001
                results.append((page_no, locator, None, exc))
    return results
