"""Маршруты прямой загрузки в S3 quarantine и подтверждения после ClamAV."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.v1.job_access import get_processing_job_or_404
from app.config import Settings, get_settings
from app.deps import get_sync_session
from app.errors import AppError, ErrorCategory, UploadErrorCode
from app.models import SourceDocument
from app.schemas.enums import ScanStatus, WorkflowStatus
from app.services.clamav import ClamAVScanner, rejection_message_for_scan
from app.services.outbox import enqueue_outbox_event
from app.services.s3 import S3StorageService
from app.services.source_formats import resolve_upload_mime

router = APIRouter(prefix="/uploads", tags=["uploads"])


class CreateUploadSessionRequest(BaseModel):
    """Запрос сессии pre-signed загрузки."""

    job_id: UUID
    filename: str
    content_type: str
    size_bytes: int = Field(gt=0)


class UploadSessionResponse(BaseModel):
    """Ответ с URL/метаданными сессии загрузки."""

    upload_session_id: str
    object_key: str
    bucket: str
    upload_url: str
    headers: dict[str, str]
    multipart: bool
    upload_id: str | None = None


class CompleteUploadRequest(BaseModel):
    """Подтверждение завершения загрузки объекта в quarantine."""

    job_id: UUID
    object_key: str
    filename: str
    declared_mime_type: str | None = None
    expected_size_bytes: int | None = None


class CompleteUploadResponse(BaseModel):
    """Результат сканирования и допуска в pipeline."""

    source_document_id: UUID
    scan_status: str
    verified_object_version_id: str | None
    content_sha256: str


class PresignMultipartPartRequest(BaseModel):
    object_key: str
    upload_id: str
    part_number: int = Field(ge=1, le=10_000)


class PresignMultipartPartResponse(BaseModel):
    upload_url: str
    headers: dict[str, str]


class CompleteMultipartUploadRequest(BaseModel):
    object_key: str
    upload_id: str
    parts: list[dict[str, str | int]]


class CompleteMultipartUploadResponse(BaseModel):
    ok: bool = True


@router.post("/sessions", response_model=UploadSessionResponse)
def create_upload_session(
    body: CreateUploadSessionRequest,
    session: Session = Depends(get_sync_session),
    settings: Settings = Depends(get_settings),
) -> UploadSessionResponse:
    """Создаёт pre-signed PUT / multipart session в quarantine prefix."""
    job = get_processing_job_or_404(session, body.job_id)
    if job.workflow_status == WorkflowStatus.CANCELLED.value:
        raise AppError(
            code="JOB_CANCELLED",
            message="Обработка отменена.",
            category=ErrorCategory.BUSINESS_VALIDATION,
            http_status=409,
            retryable=False,
        )
    files_count = session.execute(
        select(func.count()).select_from(SourceDocument).where(SourceDocument.processing_job_id == job.id)
    ).scalar_one()
    if int(files_count) >= settings.max_files_per_task:
        raise AppError(
            code=UploadErrorCode.TOO_MANY_FILES.value,
            message="Превышен лимит числа файлов в задаче.",
            category=ErrorCategory.UPLOAD_VALIDATION,
            http_status=400,
            retryable=False,
        )

    # Allowlist по расширению до S3 — как проверка формата фото до записи в storage.
    _, resolved_mime = resolve_upload_mime(filename=body.filename, declared_mime=body.content_type)

    storage = S3StorageService(settings)
    info = storage.create_upload_session(
        job_id=str(job.id),
        filename=body.filename,
        content_type=resolved_mime,
        size_bytes=body.size_bytes,
    )
    job.workflow_status = WorkflowStatus.SCANNING.value
    session.commit()
    return UploadSessionResponse(
        upload_session_id=info.upload_session_id,
        object_key=info.object_key,
        bucket=info.bucket,
        upload_url=info.upload_url,
        headers=info.headers,
        multipart=info.multipart,
        upload_id=info.upload_id,
    )


@router.post("/multipart/presign-part", response_model=PresignMultipartPartResponse)
def presign_multipart_part(
    body: PresignMultipartPartRequest,
    settings: Settings = Depends(get_settings),
) -> PresignMultipartPartResponse:
    """Выдаёт pre-signed PUT для одной части multipart-загрузки."""
    storage = S3StorageService(settings)
    url, headers = storage.presign_multipart_part(
        key=body.object_key,
        upload_id=body.upload_id,
        part_number=body.part_number,
    )
    return PresignMultipartPartResponse(upload_url=url, headers=headers)


@router.post("/multipart/complete", response_model=CompleteMultipartUploadResponse)
def complete_multipart_upload_route(
    body: CompleteMultipartUploadRequest,
    settings: Settings = Depends(get_settings),
) -> CompleteMultipartUploadResponse:
    """Собирает части multipart-загрузки в один объект quarantine."""
    storage = S3StorageService(settings)
    storage.complete_multipart_upload(
        key=body.object_key,
        upload_id=body.upload_id,
        parts=[{"part_number": int(p["part_number"]), "etag": str(p["etag"])} for p in body.parts],
    )
    return CompleteMultipartUploadResponse()


@router.post("/complete", response_model=CompleteUploadResponse)
def complete_upload(
    body: CompleteUploadRequest,
    session: Session = Depends(get_sync_session),
    settings: Settings = Depends(get_settings),
) -> CompleteUploadResponse:
    """Валидирует объект, сканирует ClamAV и допускает только CLEAN+verified VersionId."""
    job = get_processing_job_or_404(session, body.job_id)
    if job.workflow_status == WorkflowStatus.CANCELLED.value:
        raise AppError(
            code="JOB_CANCELLED",
            message="Обработка отменена.",
            category=ErrorCategory.BUSINESS_VALIDATION,
            http_status=409,
            retryable=False,
        )

    storage = S3StorageService(settings)
    _, resolved_mime = resolve_upload_mime(
        filename=body.filename,
        declared_mime=body.declared_mime_type,
    )
    stored = storage.validate_quarantine_object(
        key=body.object_key,
        declared_mime=resolved_mime,
        expected_size=body.expected_size_bytes,
        filename=body.filename,
    )
    payload = storage.get_object_bytes(
        bucket=stored.bucket,
        key=stored.key,
        version_id=stored.version_id,
    )
    scan_status = ClamAVScanner(settings).scan_bytes(payload)
    verified_version = stored.version_id if scan_status == ScanStatus.CLEAN else None

    document = SourceDocument(
        processing_job_id=job.id,
        original_filename=body.filename,
        declared_mime_type=body.declared_mime_type,
        detected_mime_type=stored.detected_mime,
        source_format=stored.detected_format,
        size_bytes=stored.size_bytes,
        content_sha256=stored.content_sha256,
        storage_key=stored.key,
        version=1,
        upload_session_id=body.object_key.split("/")[2] if "/" in body.object_key else None,
        object_version_id=stored.version_id,
        verified_object_version_id=verified_version,
        checksum_algorithm="SHA256",
        checksum_value=stored.content_sha256,
        scan_status=scan_status.value,
        scan_completed_at=datetime.now(UTC),
    )
    session.add(document)
    session.flush()

    if scan_status != ScanStatus.CLEAN:
        session.commit()
        raise AppError(
            code=scan_status.value,
            message=rejection_message_for_scan(scan_status),
            category=ErrorCategory.UPLOAD_VALIDATION,
            http_status=422,
            retryable=False,
        )

    enqueue_outbox_event(
        session,
        event_type="document.ready_for_processing",
        idempotency_key=f"document.ready:{document.id}:{verified_version}",
        payload={
            "processing_job_id": str(job.id),
            "source_document_id": str(document.id),
            "storage_key": document.storage_key,
            "verified_object_version_id": verified_version,
        },
        processing_job_id=job.id,
    )
    job.workflow_status = WorkflowStatus.PROCESSING.value
    session.commit()
    return CompleteUploadResponse(
        source_document_id=document.id,
        scan_status=scan_status.value,
        verified_object_version_id=verified_version,
        content_sha256=stored.content_sha256,
    )
