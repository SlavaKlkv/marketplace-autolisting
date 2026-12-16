"""Маршруты прямой загрузки в S3 quarantine и подтверждения после ClamAV."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.v1.job_access import get_processing_job_or_404
from app.config import Settings, get_settings
from app.deps import get_sync_session
from app.schemas.enums import WorkflowStatus
from app.services.s3 import S3StorageService
from app.services.source_formats import resolve_upload_mime
from app.services.upload_finalize import ensure_job_accepts_upload, finalize_quarantine_object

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
    ensure_job_accepts_upload(session, job, settings, additional_bytes=body.size_bytes)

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
    document = finalize_quarantine_object(
        session,
        settings,
        job=job,
        object_key=body.object_key,
        filename=body.filename,
        declared_mime_type=body.declared_mime_type,
        expected_size_bytes=body.expected_size_bytes,
    )
    return CompleteUploadResponse(
        source_document_id=document.id,
        scan_status=document.scan_status,
        verified_object_version_id=document.verified_object_version_id,
        content_sha256=document.content_sha256,
    )
