"""Общий допуск объекта quarantine в pipeline (HTTP uploads и Telegram-чат)."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import Settings
from app.errors import AppError, ErrorCategory, UploadErrorCode
from app.models import ProcessingJob, SourceDocument
from app.schemas.enums import ScanStatus, WorkflowStatus
from app.services.clamav import ClamAVScanner, rejection_message_for_scan
from app.services.outbox import enqueue_outbox_event
from app.services.s3 import S3StorageService
from app.services.source_formats import resolve_upload_mime


def ensure_job_accepts_upload(session: Session, job: ProcessingJob, settings: Settings) -> None:
    """Проверяет, что задача не отменена и не превышен лимит файлов."""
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


def put_bytes_to_quarantine(
    storage: S3StorageService,
    settings: Settings,
    *,
    job_id: UUID,
    filename: str,
    data: bytes,
    content_type: str,
) -> tuple[str, str]:
    """Пишет байты в quarantine и возвращает (object_key, resolved_mime)."""
    _, resolved_mime = resolve_upload_mime(filename=filename, declared_mime=content_type)
    session_info = storage.create_upload_session(
        job_id=str(job_id),
        filename=filename,
        content_type=resolved_mime,
        size_bytes=max(len(data), 1),
    )
    if session_info.multipart:
        raise AppError(
            code=UploadErrorCode.FILE_TOO_LARGE.value,
            message="Файл слишком большой для прямой загрузки из чата — используйте Mini App.",
            category=ErrorCategory.UPLOAD_VALIDATION,
            http_status=413,
            retryable=False,
        )
    storage.put_object_bytes(
        bucket=session_info.bucket,
        key=session_info.object_key,
        data=data,
        content_type=resolved_mime,
    )
    return session_info.object_key, resolved_mime


def finalize_quarantine_object(
    session: Session,
    settings: Settings,
    *,
    job: ProcessingJob,
    object_key: str,
    filename: str,
    declared_mime_type: str | None,
    expected_size_bytes: int | None = None,
    storage: S3StorageService | None = None,
    scanner: ClamAVScanner | None = None,
) -> SourceDocument:
    """Валидирует объект, сканирует ClamAV, создаёт SourceDocument и outbox-событие."""
    ensure_job_accepts_upload(session, job, settings)
    storage = storage or S3StorageService(settings)
    scanner = scanner or ClamAVScanner(settings)
    _, resolved_mime = resolve_upload_mime(filename=filename, declared_mime=declared_mime_type)
    stored = storage.validate_quarantine_object(
        key=object_key,
        declared_mime=resolved_mime,
        expected_size=expected_size_bytes,
        filename=filename,
    )
    payload = storage.get_object_bytes(
        bucket=stored.bucket,
        key=stored.key,
        version_id=stored.version_id,
    )
    scan_status = scanner.scan_bytes(payload)
    verified_version = stored.version_id if scan_status == ScanStatus.CLEAN else None

    document = SourceDocument(
        processing_job_id=job.id,
        original_filename=filename,
        declared_mime_type=declared_mime_type,
        detected_mime_type=stored.detected_mime,
        source_format=stored.detected_format,
        size_bytes=stored.size_bytes,
        content_sha256=stored.content_sha256,
        storage_key=stored.key,
        version=1,
        upload_session_id=object_key.split("/")[2] if "/" in object_key else None,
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
    session.refresh(document)
    return document
