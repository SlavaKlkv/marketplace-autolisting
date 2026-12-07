"""Интеграционная проверка полного корпуса QIXIN (15 PDF, 1 108 стр., 814.4 MiB) одной задачей.

Тест пропускается без `MPA_BENCHMARK_ROOT`: корпус лежит вне git (Google Drive File Stream).
Сейчас проверяется состав корпуса и устойчивость сборки; прогон полного конвейера парсинга
подключается к этому харнессу, когда доступен стенд воркеров (Этап 7+).
"""

import os
from pathlib import Path

import pytest

from app.benchmark.corpus import check_qixin_expectations, collect_corpus

_ROOT = os.getenv("MPA_BENCHMARK_ROOT", "").strip()


@pytest.mark.skipif(
    not _ROOT or not Path(_ROOT).is_dir(),
    reason="Требует MPA_BENCHMARK_ROOT с локальным пакетом MPA Benchmark (корпус QIXIN не хранится в git)",
)
def test_qixin_corpus_is_complete_and_readable() -> None:
    """Корпус QIXIN полон: 15 PDF, 1 108 страниц, ~814.4 MiB, нет нечитаемых файлов."""
    stats = collect_corpus(Path(_ROOT))
    assert check_qixin_expectations(stats) == []
