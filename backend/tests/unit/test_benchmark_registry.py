"""Тесты адаптера версий MPA Benchmark без дублирования датасетов."""

from pathlib import Path

import pytest

from app.benchmark.registry import BENCHMARK_REGISTRY_SHEET_URL, load_benchmark_release
from app.config import Settings
from app.schemas.enums import BenchmarkSplit


def test_load_benchmark_release_from_local_package() -> None:
    """Читает release_manifest и фиксирует DEV/HOLDOUT/CHALLENGE счётчики."""
    root = Path(__file__).resolve().parents[3] / ".local" / "mpa-benchmark"
    if not (root / "release_manifest.json").is_file():
        pytest.skip("Локальный пакет MPA Benchmark недоступен")

    info = load_benchmark_release(root)
    assert info.release_id.startswith("MPA-Benchmark-")
    assert info.registry_sheet_url == BENCHMARK_REGISTRY_SHEET_URL
    by_split = {item.split: item.page_count for item in info.splits}
    assert by_split[BenchmarkSplit.DEV] == 15
    assert by_split[BenchmarkSplit.HOLDOUT] == 36
    assert "gemini-3.8-flash" in info.candidate_model_ids


def test_settings_expose_benchmark_root() -> None:
    """Settings содержит путь к Benchmark и URL реестра версий."""
    settings = Settings()
    assert settings.mpa_benchmark_root.endswith("mpa-benchmark")
    assert "spreadsheets" in settings.mpa_benchmark_registry_url
