"""Тесты `ResilientVisionRouter`, discovery бесплатных моделей, cooldown и AIMD."""

from __future__ import annotations

import json
import threading
from typing import Any

import httpx
from pytest import MonkeyPatch

from app.providers.vlm import (
    AIMDThrottle,
    GeminiVisionProvider,
    ModelCooldownTracker,
    OpenRouterFreeModelDiscovery,
    OpenRouterVisionProvider,
    ResilientVisionRouter,
)
from tests.unit.vlm_provider.conftest import mock_httpx_client


def test_openrouter_free_model_discovery_filters_and_caches() -> None:
    """Discovery выбирает только бесплатные модели с image-входом и кэширует результат по TTL."""
    calls = 0

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(
            200,
            json={
                "data": [
                    {
                        "id": "paid/vl-model",
                        "architecture": {"input_modalities": ["text", "image"]},
                        "pricing": {"prompt": "0.001", "completion": "0.002"},
                    },
                    {
                        "id": "free/text-only:free",
                        "architecture": {"input_modalities": ["text"]},
                        "pricing": {"prompt": "0", "completion": "0"},
                    },
                    {
                        "id": "openrouter/free",
                        "architecture": {"input_modalities": ["text", "image"]},
                        "pricing": {"prompt": "0", "completion": "0"},
                    },
                    {
                        "id": "google/lyria-3-pro-preview",
                        "architecture": {"input_modalities": ["text", "image"], "output_modalities": ["audio"]},
                        "pricing": {"prompt": "0", "completion": "0"},
                    },
                    {
                        "id": "qwen/qwen-vl-free:free",
                        "architecture": {"input_modalities": ["text", "image"], "output_modalities": ["text"]},
                        "pricing": {"prompt": "0", "completion": "0"},
                    },
                ]
            },
        )

    discovery = OpenRouterFreeModelDiscovery(
        api_key="or-key",
        cache_seconds=300,
        client=mock_httpx_client(handler),
    )
    first = discovery.list_free_vision_models()
    second = discovery.list_free_vision_models()
    assert first == ["qwen/qwen-vl-free:free"]
    assert second == ["qwen/qwen-vl-free:free"]
    assert calls == 1


def test_openrouter_free_model_discovery_uses_redis_cache() -> None:
    """Список моделей кэшируется в Redis между экземплярами discovery."""
    store: dict[str, bytes] = {}

    class FakeRedis:
        def get(self, key: str) -> bytes | None:
            return store.get(key)

        def set(self, key: str, value: str, *, ex: int) -> None:
            store[key] = value.encode("utf-8")
            assert ex == 120

    handler_calls = 0

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal handler_calls
        handler_calls += 1
        return httpx.Response(
            200,
            json={
                "data": [
                    {
                        "id": "qwen/qwen-vl-free:free",
                        "architecture": {"input_modalities": ["text", "image"], "output_modalities": ["text"]},
                        "pricing": {"prompt": "0", "completion": "0"},
                    }
                ]
            },
        )

    first = OpenRouterFreeModelDiscovery(
        api_key="or-key",
        cache_seconds=120,
        client=mock_httpx_client(handler),
        models_redis_url="redis://127.0.0.1:6379/0",
    )
    first._redis = FakeRedis()  # noqa: SLF001

    assert first.list_free_vision_models() == ["qwen/qwen-vl-free:free"]
    assert handler_calls == 1

    second = OpenRouterFreeModelDiscovery(
        api_key="or-key",
        cache_seconds=120,
        client=mock_httpx_client(handler),
        models_redis_url="redis://127.0.0.1:6379/0",
    )
    second._redis = FakeRedis()  # noqa: SLF001
    assert second.list_free_vision_models() == ["qwen/qwen-vl-free:free"]
    assert handler_calls == 1


def test_model_cooldown_tracker_and_aimd_throttle() -> None:
    """Cooldown различает таймаут и обычный сбой; AIMD режет ёмкость при 429 и растит после серии успехов."""
    tracker = ModelCooldownTracker(cooldown_seconds=10.0, timeout_cooldown_seconds=50.0)
    assert tracker.mark_failed("gemini:gemini-4-hydrogen") == 10.0
    assert tracker.is_cooling_down("gemini:gemini-4-hydrogen")
    assert tracker.mark_failed("openrouter:m", is_timeout=True) == 50.0
    assert tracker.remaining("openrouter:m") > 10.0
    tracker.mark_success("gemini:gemini-4-hydrogen")
    assert not tracker.is_cooling_down("gemini:gemini-4-hydrogen")

    throttle = AIMDThrottle(max_concurrency=4, min_concurrency=1, increase_after_successes=5)
    assert throttle.current_limit == 4
    assert throttle.record_rate_limited() == 2
    assert throttle.record_rate_limited() == 1
    for _ in range(4):
        assert throttle.record_success() == 1
    assert throttle.record_success() == 2


def test_resilient_vision_router_priority_fallback_cooldown_and_auto_free() -> None:
    """Роутер обходит модели строго по приоритету, затем найденную free-модель и openrouter/free."""
    call_sequence: list[str] = []

    def gemini_handler(request: httpx.Request) -> httpx.Response:
        model = str(request.url).split("/models/")[1].split(":")[0]
        call_sequence.append(f"gemini:{model}")
        if model == "gemini-4-hydrogen":
            return httpx.Response(429, json={"error": "rate_limit"}, headers={"Retry-After": "15"})
        return httpx.Response(503, json={"error": "unavailable"})

    def openrouter_handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        model = body["model"]
        call_sequence.append(f"openrouter:{model}")
        if model == "openrouter/free":
            return httpx.Response(
                200,
                json={"choices": [{"message": {"content": json.dumps({"products": [{"title": "Auto Sofa"}]})}}]},
            )
        return httpx.Response(502, json={"error": "bad gateway"})

    def models_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "data": [
                    {
                        "id": "vendor/free-vision:free",
                        "architecture": {"input_modalities": ["text", "image"]},
                        "pricing": {"prompt": "0", "completion": "0"},
                    }
                ]
            },
        )

    model_priority = (
        "openrouter:nvidia/nemotron-3.5-super-vl:free,"
        "openrouter:google/gemma-4-31b-it:free,"
        "gemini:gemini-3.8-flash,"
        "gemini:gemini-4-hydrogen"
    )
    with ResilientVisionRouter(
        gemini_api_key="g-key",
        openrouter_api_key="or-key",
        model_priority=model_priority,
        gemini_provider=GeminiVisionProvider(api_key="g-key", client=mock_httpx_client(gemini_handler)),
        openrouter_provider=OpenRouterVisionProvider(
            api_key="or-key", primary_model="m", client=mock_httpx_client(openrouter_handler)
        ),
        discovery=OpenRouterFreeModelDiscovery(api_key="or-key", client=mock_httpx_client(models_handler)),
    ) as router:
        items = router.extract_products_from_image(b"\xff\xd8\xff\xe0")
        assert items == [{"title": "Auto Sofa"}]
        assert router.last_provider_used == "openrouter"
        assert router.last_model_used == "openrouter/free"
        assert call_sequence == [
            "openrouter:nvidia/nemotron-3.5-super-vl:free",
            "openrouter:google/gemma-4-31b-it:free",
            "gemini:gemini-3.8-flash",
            "gemini:gemini-4-hydrogen",
            "openrouter:vendor/free-vision:free",
            "openrouter:openrouter/free",
        ]
        # На следующем вызове упавшие модели в cooldown, поэтому роутер сразу бьёт в openrouter/free
        call_sequence.clear()
        items_second = router.extract_products_from_image(b"\xff\xd8\xff\xe0")
        assert items_second == [{"title": "Auto Sofa"}]
        assert call_sequence == ["openrouter:openrouter/free"]


def test_model_cooldown_progressive_backoff_and_cap() -> None:
    """Повторные сбои модели экспоненциально увеличивают cooldown до потолка max_cooldown_seconds."""
    tracker = ModelCooldownTracker(
        cooldown_seconds=30.0,
        timeout_cooldown_seconds=90.0,
        max_cooldown_seconds=120.0,
    )
    assert tracker.mark_failed("gemini:gemini-4-hydrogen") == 30.0
    assert tracker.mark_failed("gemini:gemini-4-hydrogen") == 60.0
    assert tracker.mark_failed("gemini:gemini-4-hydrogen") == 120.0
    assert tracker.mark_failed("gemini:gemini-4-hydrogen") == 120.0
    tracker.mark_success("gemini:gemini-4-hydrogen")
    assert tracker.mark_failed("gemini:gemini-4-hydrogen") == 30.0


def test_resilient_router_half_open_single_flight_recovery(monkeypatch: MonkeyPatch) -> None:
    """После cooldown ровно 1 поток пробует старшую модель (half-open), а при успехе трафик возвращается на неё."""
    clock = [100.0]
    monkeypatch.setattr("app.providers.vlm.resilience.time.monotonic", lambda: clock[0])

    primary_fail = True
    probe_entered = threading.Event()
    allow_probe_finish = threading.Event()
    calls: list[str] = []

    def gemini_handler(request: httpx.Request) -> httpx.Response:
        model = str(request.url).split("/models/")[1].split(":")[0]
        calls.append(model)
        if model == "gemini-4-hydrogen":
            if primary_fail:
                return httpx.Response(503, json={"error": "temporary"})
            probe_entered.set()
            allow_probe_finish.wait(timeout=2.0)
            return httpx.Response(
                200,
                json={"candidates": [{"content": {"parts": [{"text": json.dumps({"products": [{"title": "H4"}]})}]}}]},
            )
        return httpx.Response(
            200,
            json={"candidates": [{"content": {"parts": [{"text": json.dumps({"products": [{"title": "F38"}]})}]}}]},
        )

    with ResilientVisionRouter(
        gemini_api_key="g-key",
        model_priority="gemini:gemini-4-hydrogen,gemini:gemini-3.8-flash",
        discover_free=False,
        auto_free_fallback=False,
        cooldown_seconds=20.0,
        gemini_provider=GeminiVisionProvider(api_key="g-key", client=mock_httpx_client(gemini_handler)),
    ) as router:
        # 1. Старшая модель падает -> срабатывает запасная, старшая уходит в cooldown на 20 с
        res1 = router.extract_products_from_image(b"\xff\xd8\xff\xe0")
        assert res1 == [{"title": "F38"}]
        assert calls == ["gemini-4-hydrogen", "gemini-3.8-flash"]

        # 2. В течение cooldown старшая не тревожится
        calls.clear()
        clock[0] = 110.0
        res2 = router.extract_products_from_image(b"\xff\xd8\xff\xe0")
        assert res2 == [{"title": "F38"}]
        assert calls == ["gemini-3.8-flash"]

        # 3. Cooldown истёк -> поток 1 начинает half-open пробу старшей, поток 2 параллельно идёт на запасную
        calls.clear()
        primary_fail = False
        clock[0] = 125.0

        probe_result: list[list[dict[str, Any]]] = []

        def _run_probe() -> None:
            probe_result.append(router.extract_products_from_image(b"\xff\xd8\xff\xe0"))

        t1 = threading.Thread(target=_run_probe)
        t1.start()
        assert probe_entered.wait(timeout=2.0)

        res_concurrent = router.extract_products_from_image(b"\xff\xd8\xff\xe0")
        assert res_concurrent == [{"title": "F38"}]
        allow_probe_finish.set()
        t1.join(timeout=2.0)
        assert probe_result == [[{"title": "H4"}]]
        assert sorted(calls) == ["gemini-3.8-flash", "gemini-4-hydrogen"]

        # 4. Старшая модель восстановлена и обслуживает весь дальнейший трафик
        calls.clear()
        res_recovered = router.extract_products_from_image(b"\xff\xd8\xff\xe0")
        assert res_recovered == [{"title": "H4"}]
        assert calls == ["gemini-4-hydrogen"]
