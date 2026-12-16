"""Тесты ExportService: группировка, детерминизм, идемпотентность, восстановление после сбоя хранилища."""

import json
from typing import Any
from uuid import uuid4

import pytest
from sqlalchemy.orm import Session

from app.errors import AppError
from app.export.checksum import sha256_hex
from app.export.mapping import UNCLASSIFIED, ListingMapping, parse_mapping
from app.export.service import (
    JSON_CONTENT_TYPE,
    BuiltArtifact,
    ExportContext,
    ExportService,
    FxRateSnapshot,
    S3ExportStorage,
    _attachment_disposition,
    export_card_from_orm,
)
from app.models import ExportArtifact, ProcessingJob, ProductCard, ProductCardLocale
from tests.unit.stage6.conftest import FakeStorage, make_card


def _json_doc(built: list[BuiltArtifact]) -> dict[str, Any]:
    return json.loads(next(a for a in built if a.format == "JSON").content)


def test_build_artifacts_json_and_csv_with_groups(job: ProcessingJob, mapping: ListingMapping) -> None:
    """JSON и CSV строятся вместе; карточки без категории попадают в UNCLASSIFIED последней группой."""
    cards = [make_card(category=None), make_card(category="tools"), make_card(category="a")]
    built = ExportService().build_artifacts(job, cards, mapping)
    assert [a.format for a in built] == ["JSON", "CSV"]
    doc = _json_doc(built)
    assert [g["category"] for g in doc["groups"]] == ["a", "tools", UNCLASSIFIED]
    assert doc["schema"] == "mpa.export/1"
    assert doc["job_id"] == str(job.id)
    assert doc["card_count"] == 3
    csv_art = built[1]
    assert csv_art.metadata["group_counts"] == {"a": 1, "tools": 1, UNCLASSIFIED: 1}
    assert csv_art.metadata["has_unclassified"] is True
    assert csv_art.sha256 == sha256_hex(csv_art.content)
    assert csv_art.template_fingerprint == mapping.fingerprint


def test_build_is_deterministic_and_order_independent(job: ProcessingJob, mapping: ListingMapping) -> None:
    """Те же карточки в другом порядке дают те же байты и те же SHA-256."""
    cards = [make_card(title=f"T{i}", category=c) for i, c in enumerate(["x", "y", None, "x"])]
    first = ExportService().build_artifacts(job, cards, mapping)
    second = ExportService().build_artifacts(job, list(reversed(cards)), mapping)
    assert [a.sha256 for a in first] == [a.sha256 for a in second]
    assert [a.content for a in first] == [a.content for a in second]


def test_fx_and_locale_metadata(job: ProcessingJob, mapping: ListingMapping) -> None:
    """Курсы и локаль фиксируются в JSON и метаданных; курсы сортируются и нормализуются."""
    ctx = ExportContext(
        locale="ru",
        currency_code="eur",
        fx_rates=(
            FxRateSnapshot(
                base_currency="usd", quote_currency="rub", rate="90.50000", as_of="2026-12-07", source="cbr"
            ),
            FxRateSnapshot(base_currency="eur", quote_currency="usd", rate="1.1", as_of="2026-12-07", source="ecb"),
        ),
    )
    built = ExportService().build_artifacts(job, [make_card()], mapping, ctx)
    doc = _json_doc(built)
    assert doc["locale"] == "ru"
    assert doc["currency_code"] == "EUR"
    assert [r["base_currency"] for r in doc["fx_rates"]] == ["EUR", "USD"]
    assert doc["fx_rates"][1]["rate"] == "90.5"
    assert built[0].locale == "ru"
    assert built[0].currency_code == "EUR"
    assert built[0].metadata["fx_rates"] == doc["fx_rates"]
    # Контекст влияет на контрольную сумму: другой курс — другой артефакт
    other = ExportContext(locale="ru", currency_code="EUR")
    assert ExportService().build_artifacts(job, [make_card()], mapping, other)[0].sha256 != built[0].sha256


@pytest.mark.parametrize("rate", ["0", "-1", "abc", "NaN"])
def test_fx_rate_validation(rate: str) -> None:
    """Курс обязан быть положительным конечным числом."""
    with pytest.raises(ValueError):
        FxRateSnapshot(base_currency="USD", quote_currency="EUR", rate=rate, as_of="x", source="y")


def test_fx_currency_must_be_alpha() -> None:
    """Код валюты — три буквы."""
    with pytest.raises(ValueError):
        FxRateSnapshot(base_currency="U5D", quote_currency="EUR", rate="1", as_of="x", source="y")


def test_latest_version_wins_and_approved_only(job: ProcessingJob, mapping: ListingMapping) -> None:
    """Для card_id берётся максимальная версия; approved_only отбрасывает неутверждённые."""
    card_id = uuid4()
    old = make_card(card_id=card_id, version=1, title="Old")
    new = make_card(card_id=card_id, version=2, title="New", approval="PENDING")
    approved = make_card(title="Fine")
    service = ExportService()
    doc = _json_doc(service.build_artifacts(job, [old, new, approved], mapping))
    titles = sorted(i["listing"]["title"] for g in doc["groups"] for i in g["items"])
    assert titles == ["Fine", "New"]
    only = _json_doc(service.build_artifacts(job, [old, new, approved], mapping, ExportContext(approved_only=True)))
    assert [i["listing"]["title"] for g in only["groups"] for i in g["items"]] == ["Fine"]


def test_persist_is_idempotent(
    session: Session, job: ProcessingJob, mapping: ListingMapping, storage: FakeStorage
) -> None:
    """Повторный экспорт не пишет в S3 и не создаёт строк: возвращаются те же артефакты."""
    service = ExportService(storage)
    cards = [make_card(), make_card(category=None)]
    first = service.export(session, job, cards, mapping)
    session.commit()
    assert [r.reused for r in first] == [False, False]
    assert storage.put_calls == 2

    second = service.export(session, job, list(reversed(cards)), mapping)
    assert [r.reused for r in second] == [True, True]
    assert [r.artifact.id for r in second] == [r.artifact.id for r in first]
    assert storage.put_calls == 2
    assert session.query(ExportArtifact).count() == 2
    for result in first:
        key = result.artifact.storage_key
        assert key.startswith(f"exports/{job.id}/default_woocommerce/1/")
        assert sha256_hex(storage.objects[key]) == result.artifact.content_sha256
        assert result.artifact.metadata_json["size_bytes"] == len(storage.objects[key])


def test_changed_cards_create_new_artifacts_and_keep_history(
    session: Session, job: ProcessingJob, mapping: ListingMapping, storage: FakeStorage
) -> None:
    """Изменение карточки даёт новый артефакт; прежние сохраняются для аудита."""
    service = ExportService(storage)
    card_id = uuid4()
    service.export(session, job, [make_card(card_id=card_id, title="A")], mapping)
    service.export(session, job, [make_card(card_id=card_id, version=2, title="B")], mapping)
    session.commit()
    assert session.query(ExportArtifact).count() == 4


def test_resume_after_storage_failure(
    session: Session, job: ProcessingJob, mapping: ListingMapping, storage: FakeStorage
) -> None:
    """Сбой S3 на втором артефакте: JSON сохранён, CSV — нет; повтор дозаписывает только недостающее."""
    service = ExportService(storage)
    cards = [make_card()]
    storage.fail_next = 0
    built = service.build_artifacts(job, cards, mapping)
    # Первый put успешен, второй падает
    original_put = storage.put_bytes
    calls = {"n": 0}

    def flaky(**kwargs: object) -> None:
        calls["n"] += 1
        if calls["n"] == 2:
            storage.fail_next = 1
        original_put(**kwargs)  # type: ignore[arg-type]

    storage.put_bytes = flaky  # type: ignore[method-assign]
    with pytest.raises(AppError) as err:
        service.persist_artifacts(session, job, built)
    assert err.value.retryable is True
    session.commit()
    assert session.query(ExportArtifact).count() == 1  # JSON уже записан, CSV — нет

    storage.put_bytes = original_put  # type: ignore[method-assign]
    results = service.persist_artifacts(session, job, built)
    session.commit()
    assert [r.reused for r in results] == [True, False]
    assert session.query(ExportArtifact).count() == 2


def test_storage_failure_leaves_no_row(
    session: Session, job: ProcessingJob, mapping: ListingMapping, storage: FakeStorage
) -> None:
    """Если объект не записан, строка ExportArtifact не создаётся."""
    storage.fail_next = 1
    with pytest.raises(AppError):
        ExportService(storage).export(session, job, [make_card()], mapping)
    assert session.query(ExportArtifact).count() == 0


def test_service_without_storage_fails_cleanly(session: Session, job: ProcessingJob, mapping: ListingMapping) -> None:
    """Без хранилища сохранение и ссылка скачивания дают конфигурационную ошибку."""
    service = ExportService()
    with pytest.raises(AppError) as err:
        service.export(session, job, [make_card()], mapping)
    assert err.value.code == "EXPORT_STORAGE_NOT_CONFIGURED"
    with pytest.raises(AppError):
        service.download_url(ExportArtifact(storage_key="k"))


def test_download_url_uses_storage(storage: FakeStorage) -> None:
    """Ссылка строится по storage_key артефакта и передаёт имя файла с типом содержимого."""
    calls: list[dict[str, object]] = []

    class _RecordingStorage(FakeStorage):
        def download_url(self, *, key: str, filename: str | None = None, content_type: str | None = None) -> str:
            calls.append({"key": key, "filename": filename, "content_type": content_type})
            return super().download_url(key=key)

    from datetime import UTC, datetime

    artifact = ExportArtifact(
        template_code="default_woocommerce",
        format="JSON",
        storage_key="exports/x.json",
        created_at=datetime(2026, 12, 17, 10, 0, tzinfo=UTC),
    )
    url = ExportService(_RecordingStorage()).download_url(artifact)
    assert url == "https://s3.test/exports/x.json?sig=1"
    assert calls == [
        {
            "key": "exports/x.json",
            "filename": "default_woocommerce-2026-12-17.json",
            "content_type": None,
        }
    ]


def test_mapping_change_changes_template_fingerprint(job: ProcessingJob, mapping: ListingMapping) -> None:
    """Новая версия mapping отражается в артефакте (template_version/fingerprint)."""
    raw = mapping.config.model_dump(mode="json", exclude={"fingerprint"})
    raw["version"] = "2"
    v2 = parse_mapping(raw)
    a1 = ExportService().build_artifacts(job, [make_card()], mapping)[0]
    a2 = ExportService().build_artifacts(job, [make_card()], v2)[0]
    assert (a1.template_version, a2.template_version) == ("1", "2")
    assert a1.template_fingerprint != a2.template_fingerprint
    assert a1.sha256 != a2.sha256


def test_export_card_from_orm(session: Session, job: ProcessingJob) -> None:
    """ORM-карточка с локалями преобразуется в ExportCard."""
    card = ProductCard(
        card_id=uuid4(),
        version=3,
        fingerprint="fp",
        processing_job_id=job.id,
        approval_status="APPROVED",
        category_code="tools",
        payload={"brand_name": "ACME"},
    )
    session.add(card)
    session.flush()
    session.add(ProductCardLocale(product_card_id=card.id, locale="en", title="T", description="D", fields={"x": 1}))
    session.commit()
    session.refresh(card)
    exported = export_card_from_orm(card)
    assert exported.version == 3
    assert exported.locales["en"] == {"x": 1, "title": "T", "description": "D"}


def test_s3_export_storage_delegates() -> None:
    """S3ExportStorage передаёт бакет, ключ и sha256 в S3StorageService."""
    calls: dict[str, object] = {}

    class _S3:
        def put_object_bytes(self, **kwargs: object) -> None:
            calls["put"] = kwargs

        def presigned_get_url(self, **kwargs: object) -> str:
            calls["get"] = kwargs
            return "https://signed"

    storage = S3ExportStorage(_S3(), "bucket")  # type: ignore[arg-type]
    storage.put_bytes(key="k", data=b"d", content_type="text/csv", sha256="abc")
    assert storage.download_url(key="k") == "https://signed"
    assert calls["put"] == {
        "bucket": "bucket",
        "key": "k",
        "data": b"d",
        "content_type": "text/csv",
        "metadata": {"sha256": "abc"},
    }
    assert calls["get"] == {
        "bucket": "bucket",
        "key": "k",
        "content_disposition": None,
        "content_type": None,
    }


def test_s3_export_storage_passes_attachment_disposition() -> None:
    """Имя файла и content_type из артефакта становятся attachment-ответом ссылки.

    Иначе браузер открывает JSON/CSV в новой вкладке вместо скачивания.
    """
    calls: dict[str, object] = {}

    class _S3:
        def put_object_bytes(self, **kwargs: object) -> None:
            calls["put"] = kwargs

        def presigned_get_url(self, **kwargs: object) -> str:
            calls["get"] = kwargs
            return "https://signed"

    storage = S3ExportStorage(_S3(), "bucket")  # type: ignore[arg-type]
    url = storage.download_url(
        key="exports/k.json", filename="default_woocommerce-2026-12-17.json", content_type=JSON_CONTENT_TYPE
    )
    assert url == "https://signed"
    get = calls["get"]
    assert isinstance(get, dict)
    assert get["bucket"] == "bucket"
    assert get["key"] == "exports/k.json"
    assert get["content_type"] == JSON_CONTENT_TYPE
    disposition = str(get["content_disposition"])
    assert disposition.startswith('attachment; filename="default_woocommerce-2026-12-17.json"')


def test_attachment_disposition_keeps_non_ascii_name() -> None:
    """RFC 5987 filename* сохраняет кириллицу и убирает путь/кавычки."""
    disposition = _attachment_disposition('папка/экспорт "заказ".csv')
    assert disposition.startswith('attachment; filename=" .csv"')
    assert "/" not in disposition.split(";", 1)[1].split("filename*=")[0].split("=", 1)[1]
    assert "filename*=UTF-8''%D1%8D%D0%BA%D1%81%D0%BF%D0%BE%D1%80%D1%82" in disposition
