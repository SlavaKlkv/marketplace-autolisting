"""API загрузки: sessions, multipart, complete — с моками S3 и ClamAV."""

from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
import pytest
from sqlalchemy.orm import Session

from app.models import ProcessingJob, SourceDocument
from app.schemas.enums import ScanStatus
from app.services.clamav import ScanResult
from app.services.s3 import StoredObjectInfo, UploadSessionInfo
from tests.unit.stage5.conftest import override_settings


@pytest.fixture
def storage_mocks(monkeypatch: pytest.MonkeyPatch) -> dict[str, MagicMock]:
    """Подменяет методы S3StorageService и ClamAVScanner на уровне класса."""
    create_session = MagicMock(
        return_value=UploadSessionInfo(
            upload_session_id="sess-1",
            object_key="quarantine/job/sess-1/a.pdf",
            bucket="quarantine",
            upload_url="https://s3.example/put",
            headers={"Content-Type": "application/pdf"},
            multipart=False,
            upload_id=None,
        )
    )
    presign_part = MagicMock(return_value=("https://s3.example/part/1", {"x-amz": "1"}))
    complete_multipart = MagicMock()
    validate = MagicMock(
        return_value=StoredObjectInfo(
            bucket="quarantine",
            key="quarantine/job/sess-1/a.pdf",
            version_id="v1",
            etag='"abc"',
            size_bytes=12,
            content_sha256="a" * 64,
            detected_format="PDF",
            detected_mime="application/pdf",
        )
    )
    get_bytes = MagicMock(return_value=b"%PDF-1.4")
    scan = MagicMock(return_value=ScanResult(ScanStatus.CLEAN))

    monkeypatch.setattr("app.api.v1.uploads.S3StorageService.create_upload_session", create_session)
    monkeypatch.setattr("app.api.v1.uploads.S3StorageService.presign_multipart_part", presign_part)
    monkeypatch.setattr("app.api.v1.uploads.S3StorageService.complete_multipart_upload", complete_multipart)
    # complete → finalize_quarantine_object
    monkeypatch.setattr("app.services.upload_finalize.S3StorageService.validate_quarantine_object", validate)
    monkeypatch.setattr("app.services.upload_finalize.S3StorageService.get_object_bytes", get_bytes)
    monkeypatch.setattr("app.services.upload_finalize.ClamAVScanner.scan_bytes_detailed", scan)

    return {
        "create_session": create_session,
        "presign_part": presign_part,
        "complete_multipart": complete_multipart,
        "validate": validate,
        "get_bytes": get_bytes,
        "scan": scan,
    }


def test_create_upload_session_and_complete(
    client: TestClient,
    job: ProcessingJob,
    session: Session,
    storage_mocks: dict[str, MagicMock],
) -> None:
    """Создание сессии переводит job в SCANNING; complete — в PROCESSING и пишет SourceDocument."""
    created = client.post(
        "/api/v1/uploads/sessions",
        json={
            "job_id": str(job.id),
            "filename": "a.pdf",
            "content_type": "application/pdf",
            "size_bytes": 12,
        },
    )
    assert created.status_code == 200
    body = created.json()
    assert body["upload_url"] == "https://s3.example/put"
    assert body["multipart"] is False
    session.refresh(job)
    assert job.workflow_status == "SCANNING"

    completed = client.post(
        "/api/v1/uploads/complete",
        json={
            "job_id": str(job.id),
            "object_key": body["object_key"],
            "filename": "a.pdf",
            "declared_mime_type": "application/pdf",
            "expected_size_bytes": 12,
        },
    )
    assert completed.status_code == 200
    payload = completed.json()
    assert payload["scan_status"] == ScanStatus.CLEAN.value
    assert payload["verified_object_version_id"] == "v1"
    session.refresh(job)
    assert job.workflow_status == "PROCESSING"
    docs = session.query(SourceDocument).filter_by(processing_job_id=job.id).all()
    assert len(docs) == 1
    assert docs[0].content_sha256 == "a" * 64


def test_complete_upload_idempotent_same_sha(
    client: TestClient,
    job: ProcessingJob,
    session: Session,
    storage_mocks: dict[str, MagicMock],
) -> None:
    """Повтор complete с тем же content_sha256 возвращает существующий документ, без 500."""
    first = client.post(
        "/api/v1/uploads/complete",
        json={
            "job_id": str(job.id),
            "object_key": "quarantine/job/sess-1/a.pdf",
            "filename": "a.pdf",
            "declared_mime_type": "application/pdf",
            "expected_size_bytes": 12,
        },
    )
    assert first.status_code == 200
    first_id = first.json()["source_document_id"]

    second = client.post(
        "/api/v1/uploads/complete",
        json={
            "job_id": str(job.id),
            "object_key": "quarantine/job/sess-2/a.pdf",
            "filename": "a.pdf",
            "declared_mime_type": "application/pdf",
            "expected_size_bytes": 12,
        },
    )
    assert second.status_code == 200
    assert second.json()["source_document_id"] == first_id
    docs = session.query(SourceDocument).filter_by(processing_job_id=job.id).all()
    assert len(docs) == 1
    assert docs[0].id == UUID(first_id)


def test_create_upload_session_too_many_files(
    client: TestClient,
    job: ProcessingJob,
    session: Session,
    storage_mocks: dict[str, MagicMock],
) -> None:
    """Лимит max_files_per_task блокирует новую сессию."""
    override_settings(client, max_files_per_task=1)
    session.add(
        SourceDocument(
            processing_job_id=job.id,
            original_filename="first.pdf",
            content_sha256="b" * 64,
            storage_key="k1",
        )
    )
    session.commit()

    response = client.post(
        "/api/v1/uploads/sessions",
        json={
            "job_id": str(job.id),
            "filename": "second.pdf",
            "content_type": "application/pdf",
            "size_bytes": 10,
        },
    )
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "TOO_MANY_FILES"
    storage_mocks["create_session"].assert_not_called()


def test_create_upload_session_rejects_unsupported_extension(
    client: TestClient,
    job: ProcessingJob,
    storage_mocks: dict[str, MagicMock],
) -> None:
    """Неподдерживаемое расширение отклоняется до pre-signed/S3 (как формат фото до storage)."""
    response = client.post(
        "/api/v1/uploads/sessions",
        json={
            "job_id": str(job.id),
            "filename": "unsupported-sample.svg",
            "content_type": "image/svg+xml",
            "size_bytes": 32,
        },
    )
    assert response.status_code == 415
    assert response.json()["error"]["code"] == "UNSUPPORTED_FORMAT"
    storage_mocks["create_session"].assert_not_called()


def test_create_upload_session_resolves_mime_from_extension(
    client: TestClient,
    job: ProcessingJob,
    storage_mocks: dict[str, MagicMock],
) -> None:
    """Пустой/octet-stream MIME для .txt подставляется по расширению до создания сессии."""
    response = client.post(
        "/api/v1/uploads/sessions",
        json={
            "job_id": str(job.id),
            "filename": "notes.txt",
            "content_type": "application/octet-stream",
            "size_bytes": 5,
        },
    )
    assert response.status_code == 200
    storage_mocks["create_session"].assert_called_once()
    kwargs = storage_mocks["create_session"].call_args.kwargs
    assert kwargs["content_type"] == "text/plain"
    assert kwargs["filename"] == "notes.txt"


def test_multipart_presign_and_complete(
    client: TestClient,
    storage_mocks: dict[str, MagicMock],
) -> None:
    """Multipart: presign-part и complete вызывают S3-методы."""
    part = client.post(
        "/api/v1/uploads/multipart/presign-part",
        json={"object_key": "quarantine/k", "upload_id": "up-1", "part_number": 1},
    )
    assert part.status_code == 200
    assert part.json()["upload_url"].endswith("/part/1")

    done = client.post(
        "/api/v1/uploads/multipart/complete",
        json={
            "object_key": "quarantine/k",
            "upload_id": "up-1",
            "parts": [{"part_number": 1, "etag": '"e1"'}],
        },
    )
    assert done.status_code == 200
    assert done.json() == {"ok": True}
    storage_mocks["complete_multipart"].assert_called_once()


@pytest.mark.parametrize(
    ("scan_status", "message_fragment"),
    [
        (ScanStatus.INFECTED, "обнаружил угрозу"),
        (ScanStatus.SCAN_LIMIT_EXCEEDED, "превышен лимит"),
        (ScanStatus.SCAN_ERROR, "Антивирус временно недоступен"),
    ],
)
def test_complete_upload_rejects_non_clean_scan(
    client: TestClient,
    job: ProcessingJob,
    storage_mocks: dict[str, MagicMock],
    scan_status: ScanStatus,
    message_fragment: str,
) -> None:
    """Non-CLEAN скан → 422, код статуса и различимое сообщение без verified VersionId."""
    storage_mocks["scan"].return_value = ScanResult(scan_status)
    response = client.post(
        "/api/v1/uploads/complete",
        json={
            "job_id": str(job.id),
            "object_key": "quarantine/job/sess-1/a.pdf",
            "filename": "a.pdf",
        },
    )
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == scan_status.value
    assert message_fragment in error["message"]
    assert error["message"] != "Файл не допущен в pipeline после антивирусной проверки."


def test_upload_session_unknown_job(client: TestClient, storage_mocks: dict[str, Any]) -> None:
    """Несуществующий job → 404."""
    response = client.post(
        "/api/v1/uploads/sessions",
        json={
            "job_id": str(uuid4()),
            "filename": "a.pdf",
            "content_type": "application/pdf",
            "size_bytes": 10,
        },
    )
    assert response.status_code == 404


def test_create_upload_session_task_size_exceeded(
    client: TestClient,
    job: ProcessingJob,
    session: Session,
    storage_mocks: dict[str, MagicMock],
) -> None:
    """Сумма уже загруженных файлов и заявленного размера не должна превышать max_task_size_gib."""
    override_settings(client, max_task_size_gib=1, max_file_size_mib=1024)
    session.add(
        SourceDocument(
            processing_job_id=job.id,
            original_filename="first.pdf",
            content_sha256="b" * 64,
            storage_key="k1",
            size_bytes=1024 * 1024 * 1024,
        )
    )
    session.commit()

    response = client.post(
        "/api/v1/uploads/sessions",
        json={
            "job_id": str(job.id),
            "filename": "second.pdf",
            "content_type": "application/pdf",
            "size_bytes": 10,
        },
    )
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "TASK_SIZE_EXCEEDED"
    storage_mocks["create_session"].assert_not_called()
