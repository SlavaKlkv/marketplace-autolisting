"""Тесты put/presign в S3StorageService и харнесса корпуса QIXIN."""

from pathlib import Path
from typing import Any, cast

import pytest

from app.benchmark.corpus import (
    QIXIN_EXPECTED_PAGES,
    QIXIN_EXPECTED_PDF_COUNT,
    CorpusStats,
    check_qixin_expectations,
    collect_corpus,
)
from app.config import Settings
from app.errors import AppError
from app.services.s3 import S3StorageService


class _Client:
    def __init__(self, fail: bool = False) -> None:
        self.fail = fail
        self.put: dict[str, Any] = {}
        self.presign: dict[str, Any] = {}

    def put_object(self, **kwargs: Any) -> None:
        if self.fail:
            raise RuntimeError("boom")
        self.put = kwargs

    def generate_presigned_url(self, op: str, Params: dict[str, str], ExpiresIn: int) -> str:  # noqa: N803
        self.presign = {"op": op, "params": Params, "expires_in": ExpiresIn}
        return f"https://signed/{op}/{Params['Key']}?ttl={ExpiresIn}"


def test_put_object_bytes_and_presign() -> None:
    """Запись передаёт тело, тип и метаданные; presign использует TTL из настроек."""
    client = _Client()
    service = S3StorageService(Settings(), client=cast(Any, client))
    service.put_object_bytes(bucket="b", key="k", data=b"x", content_type="text/csv", metadata={"sha256": "1"})
    assert client.put["Body"] == b"x"
    assert client.put["Metadata"] == {"sha256": "1"}
    assert service.presigned_get_url(bucket="b", key="k") == "https://signed/get_object/k?ttl=900"
    assert client.presign["params"] == {"Bucket": "b", "Key": "k"}


def test_presigned_get_url_signs_attachment_response_overrides() -> None:
    """content_disposition/content_type уходят в подписанные response-оверрайды S3."""
    client = _Client()
    service = S3StorageService(Settings(), client=cast(Any, client))
    service.presigned_get_url(
        bucket="b",
        key="exports/x.json",
        content_disposition='attachment; filename="x.json"',
        content_type="application/json; charset=utf-8",
    )
    assert client.presign["params"] == {
        "Bucket": "b",
        "Key": "exports/x.json",
        "ResponseContentDisposition": 'attachment; filename="x.json"',
        "ResponseContentType": "application/json; charset=utf-8",
    }


def test_put_object_bytes_percent_encodes_non_ascii_metadata() -> None:
    """Кириллица и NBSP в имени файла кодируются в ASCII — иначе boto3 отклоняет Metadata."""
    client = _Client()
    service = S3StorageService(Settings(), client=cast(Any, client))
    original = "Снимок экрана\xa0— 2026-12-11 в\xa019.24.06.png"
    service.put_object_bytes(
        bucket="b",
        key="k",
        data=b"x",
        content_type="image/png",
        metadata={"filename": original, "sha256": "abc"},
    )
    meta = client.put["Metadata"]
    assert meta["sha256"] == "abc"
    assert meta["filename"].isascii()
    assert original not in meta["filename"]
    assert "%D0%A1" in meta["filename"]


def test_put_object_failure_is_retryable_app_error() -> None:
    """Сбой S3 превращается в повторяемую ошибку STORAGE_ERROR."""
    service = S3StorageService(Settings(), client=cast(Any, _Client(fail=True)))
    with pytest.raises(AppError) as err:
        service.put_object_bytes(bucket="b", key="k", data=b"x", content_type="text/plain")
    assert err.value.code == "STORAGE_ERROR"
    assert err.value.retryable is True


def _make_pdf(path: Path, pages: int) -> None:
    """Файл-заглушка: число страниц записано в тексте (реальный PyMuPDF в unit-тестах не нужен)."""
    path.write_text(f"pages={pages}", encoding="utf-8")


def _fake_counter(path: Path) -> int:
    text = path.read_text(encoding="utf-8")
    if not text.startswith("pages="):
        raise ValueError("не PDF")
    return int(text.removeprefix("pages="))


def test_collect_corpus_counts_and_isolates_unreadable(tmp_path: Path) -> None:
    """Харнесс считает PDF и страницы рекурсивно; битый файл не прерывает сбор."""
    (tmp_path / "sub").mkdir()
    _make_pdf(tmp_path / "a.pdf", 2)
    _make_pdf(tmp_path / "sub" / "b.pdf", 3)
    (tmp_path / "broken.pdf").write_bytes(b"not a pdf")
    stats = collect_corpus(tmp_path, _fake_counter)
    assert (stats.pdf_count, stats.total_pages) == (2, 5)
    assert [p.name for p in stats.unreadable] == ["broken.pdf"]
    assert stats.total_size_mib > 0


def test_collect_corpus_missing_root(tmp_path: Path) -> None:
    """Несуществующий корень — явная ошибка."""
    with pytest.raises(FileNotFoundError):
        collect_corpus(tmp_path / "absent", _fake_counter)


def test_qixin_expectations_report_mismatches(tmp_path: Path) -> None:
    """Неполный корпус даёт перечень расхождений, пустой список возможен только для полного."""
    _make_pdf(tmp_path / "a.pdf", 1)
    problems = check_qixin_expectations(collect_corpus(tmp_path, _fake_counter))
    assert any(str(QIXIN_EXPECTED_PDF_COUNT) in p for p in problems)
    assert any(str(QIXIN_EXPECTED_PAGES) in p for p in problems)
    assert any("размер" in p for p in problems)
    assert check_qixin_expectations(CorpusStats(files=())) != []


def test_qixin_expectations_pass_for_matching_corpus_and_flag_unreadable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Корпус с ожидаемыми параметрами проходит проверку; нечитаемый PDF добавляет проблему."""
    from app.benchmark import corpus

    _make_pdf(tmp_path / "a.pdf", 2)
    stats = collect_corpus(tmp_path, _fake_counter)
    monkeypatch.setattr(corpus, "QIXIN_EXPECTED_PDF_COUNT", 1)
    monkeypatch.setattr(corpus, "QIXIN_EXPECTED_PAGES", 2)
    monkeypatch.setattr(corpus, "QIXIN_EXPECTED_SIZE_MIB", stats.total_size_mib)
    assert check_qixin_expectations(stats) == []

    (tmp_path / "bad.pdf").write_bytes(b"x")
    with_bad = collect_corpus(tmp_path, _fake_counter)
    assert check_qixin_expectations(with_bad) == ["нечитаемых PDF: 1"]
