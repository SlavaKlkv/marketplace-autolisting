"""Unit-тесты адаптера версий MPA Benchmark без доступа к локальному пакету."""

import json
from pathlib import Path

from app.benchmark.registry import BENCHMARK_REGISTRY_SHEET_URL, load_benchmark_release
from app.config import Settings
from app.schemas.enums import BenchmarkSplit


def test_load_benchmark_release_from_fixture_manifest(tmp_path: Path) -> None:
    """Читает fixture-манифест и фиксирует сплиты и candidate model ids."""
    manifest = {
        "release_id": "MPA-Benchmark-fixture-1",
        "created_date": "2026-12-07",
        "status": "FIXTURE",
        "dataset_counts": {
            "qixin_splits": {"DEV": 15, "OCR_HOLDOUT": 36},
            "synthetic_structured_samples": 3,
            "public": {"doclaynet": 1},
        },
        "qixin_split_integrity": "FIXTURE",
        "candidate_models": [
            {
                "provider": "openrouter_nemotron_super_vl",
                "model_id": "nvidia/nemotron-3.5-super-vl:free",
            },
            {
                "provider": "openrouter_nemotron_nano_omni",
                "model_id": "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning:free",
            },
        ],
    }
    (tmp_path / "release_manifest.json").write_text(
        json.dumps(manifest),
        encoding="utf-8",
    )

    info = load_benchmark_release(tmp_path)
    assert info.release_id == "MPA-Benchmark-fixture-1"
    assert info.registry_sheet_url == BENCHMARK_REGISTRY_SHEET_URL
    by_split = {item.split: item.page_count for item in info.splits}
    assert by_split[BenchmarkSplit.DEV] == 15
    assert by_split[BenchmarkSplit.HOLDOUT] == 36
    assert by_split[BenchmarkSplit.CHALLENGE] == 3
    assert info.candidate_model_ids == [
        "nvidia/nemotron-3.5-super-vl:free",
        "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning:free",
    ]


def test_settings_expose_benchmark_registry_url() -> None:
    """Settings содержит URL реестра версий Benchmark (корень пакета — только локально)."""
    settings = Settings()
    assert isinstance(settings.mpa_benchmark_root, str)
    assert "spreadsheets" in settings.mpa_benchmark_registry_url
