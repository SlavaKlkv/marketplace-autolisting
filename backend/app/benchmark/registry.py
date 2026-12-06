"""Чтение манифеста MPA Benchmark и фиксация версий DEV/HOLDOUT/CHALLENGE."""

from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.enums import BenchmarkSplit

BENCHMARK_REGISTRY_SHEET_URL = (
    "https://docs.google.com/spreadsheets/d/1VKc3jbUEE4bjr0chWQXiZfEnXOIOUG7UtLtn2z2p0RY/edit"
)


class BenchmarkSplitManifest(BaseModel):
    """Счётчики и идентификаторы фиксированной выборки Benchmark."""

    model_config = ConfigDict(extra="forbid")

    split: BenchmarkSplit
    page_count: int = Field(ge=0)
    notes: str | None = None


class BenchmarkReleaseInfo(BaseModel):
    """Снимок версии локального пакета Benchmark без копирования файлов в git."""

    model_config = ConfigDict(extra="forbid")

    release_id: str
    created_date: str | None = None
    status: str
    registry_sheet_url: str = BENCHMARK_REGISTRY_SHEET_URL
    splits: list[BenchmarkSplitManifest]
    qixin_split_integrity: str | None = None
    candidate_model_ids: list[str] = Field(default_factory=list)
    root_path: str


def load_benchmark_release(root: Path) -> BenchmarkReleaseInfo:
    """Загружает `release_manifest.json` из локального корня MPA Benchmark."""
    import json

    manifest_path = root / "release_manifest.json"
    if not manifest_path.is_file():
        raise FileNotFoundError(f"Не найден манифест Benchmark: {manifest_path}")

    raw: dict[str, Any] = json.loads(manifest_path.read_text(encoding="utf-8"))
    counts = raw.get("dataset_counts", {}).get("qixin_splits", {})
    splits = [
        BenchmarkSplitManifest(
            split=BenchmarkSplit.DEV,
            page_count=int(counts.get("DEV", 0)),
            notes="Настройка профиля и параметров; не использовать как итоговую оценку",
        ),
        BenchmarkSplitManifest(
            split=BenchmarkSplit.HOLDOUT,
            page_count=int(counts.get("OCR_HOLDOUT", 0)),
            notes="OCR HOLDOUT; итоговая оценка без подбора инструкций",
        ),
        BenchmarkSplitManifest(
            split=BenchmarkSplit.CHALLENGE,
            page_count=int(raw.get("dataset_counts", {}).get("synthetic_structured_samples", 0)),
            notes="Синтетические и пограничные сценарии",
        ),
        BenchmarkSplitManifest(
            split=BenchmarkSplit.PUBLIC,
            page_count=int(
                sum(int(v) for v in raw.get("dataset_counts", {}).get("public", {}).values() if isinstance(v, int))
            ),
            notes="Внешние PUBLIC-наборы; метрики не смешивать с QIXIN",
        ),
    ]
    candidate_model_ids = [
        str(item.get("model_id"))
        for item in raw.get("candidate_models", [])
        if isinstance(item, dict) and item.get("model_id")
    ]
    return BenchmarkReleaseInfo(
        release_id=str(raw.get("release_id", "unknown")),
        created_date=raw.get("created_date"),
        status=str(raw.get("status", "UNKNOWN")),
        splits=splits,
        qixin_split_integrity=raw.get("qixin_split_integrity"),
        candidate_model_ids=candidate_model_ids,
        root_path=str(root.resolve()),
    )
