"""Адаптер подключения локального пакета MPA Benchmark без дублирования датасетов."""

from app.benchmark.registry import (
    BENCHMARK_REGISTRY_SHEET_URL,
    BenchmarkReleaseInfo,
    BenchmarkSplitManifest,
    load_benchmark_release,
)

__all__ = [
    "BENCHMARK_REGISTRY_SHEET_URL",
    "BenchmarkReleaseInfo",
    "BenchmarkSplitManifest",
    "load_benchmark_release",
]
