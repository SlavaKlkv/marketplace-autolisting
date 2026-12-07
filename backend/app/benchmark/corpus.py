"""Харнесс загрузки корпуса QIXIN (15 PDF, 1 108 стр., 814.4 MiB) одной задачей.

Корпус лежит вне git, путь берётся только из `MPA_BENCHMARK_ROOT`. Харнесс считает фактический состав
корпуса и проверяет его против ожиданий этапа 6; сам прогон полного конвейера подключается позже,
когда стенд с реальными воркерами доступен (см. интеграционный тест `test_qixin_corpus.py`).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

# Ожидаемый состав корпуса QIXIN из ROADMAP (этап 6)
QIXIN_EXPECTED_PDF_COUNT = 15
QIXIN_EXPECTED_PAGES = 1108
QIXIN_EXPECTED_SIZE_MIB = 814.4
QIXIN_SIZE_TOLERANCE_MIB = 0.5

_MIB = 1024 * 1024


@dataclass(frozen=True, slots=True)
class CorpusFile:
    """Один PDF корпуса."""

    path: Path
    size_bytes: int
    pages: int


@dataclass(frozen=True, slots=True)
class CorpusStats:
    """Сводка корпуса: состав и проблемы чтения."""

    files: tuple[CorpusFile, ...]
    unreadable: tuple[Path, ...] = field(default_factory=tuple)

    @property
    def pdf_count(self) -> int:
        """Число читаемых PDF."""
        return len(self.files)

    @property
    def total_pages(self) -> int:
        """Суммарное число страниц."""
        return sum(f.pages for f in self.files)

    @property
    def total_size_mib(self) -> float:
        """Суммарный размер в MiB."""
        return sum(f.size_bytes for f in self.files) / _MIB


PageCounter = Callable[[Path], int]


def count_pdf_pages(path: Path) -> int:  # pragma: no cover - требует реальный PyMuPDF и PDF
    """Считает страницы PDF через PyMuPDF (импорт отложен: тяжёлая нативная зависимость)."""
    import pymupdf

    with pymupdf.open(path) as document:
        return int(document.page_count)


def collect_corpus(root: Path, page_counter: PageCounter = count_pdf_pages) -> CorpusStats:
    """Рекурсивно собирает PDF корпуса; нечитаемые файлы не прерывают сбор, а попадают в `unreadable`."""
    if not root.is_dir():
        raise FileNotFoundError(f"Каталог корпуса не найден: {root}")
    files: list[CorpusFile] = []
    unreadable: list[Path] = []
    for path in sorted(root.rglob("*.pdf")):
        try:
            pages = page_counter(path)
            files.append(CorpusFile(path=path, size_bytes=path.stat().st_size, pages=pages))
        except Exception:
            unreadable.append(path)
    return CorpusStats(files=tuple(files), unreadable=tuple(unreadable))


def check_qixin_expectations(stats: CorpusStats) -> list[str]:
    """Возвращает список расхождений с ожиданиями QIXIN; пустой список — корпус полный."""
    problems: list[str] = []
    if stats.unreadable:
        problems.append(f"нечитаемых PDF: {len(stats.unreadable)}")
    if stats.pdf_count != QIXIN_EXPECTED_PDF_COUNT:
        problems.append(f"PDF: {stats.pdf_count} вместо {QIXIN_EXPECTED_PDF_COUNT}")
    if stats.total_pages != QIXIN_EXPECTED_PAGES:
        problems.append(f"страниц: {stats.total_pages} вместо {QIXIN_EXPECTED_PAGES}")
    if abs(stats.total_size_mib - QIXIN_EXPECTED_SIZE_MIB) > QIXIN_SIZE_TOLERANCE_MIB:
        problems.append(f"размер: {stats.total_size_mib:.1f} MiB вместо {QIXIN_EXPECTED_SIZE_MIB} MiB")
    return problems
