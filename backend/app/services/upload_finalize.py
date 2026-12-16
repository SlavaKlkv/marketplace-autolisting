"""Общий допуск объекта quarantine в pipeline (HTTP uploads и Telegram-чат)."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import Settings
from app.errors import AppError, ErrorCategory, UploadErrorCode
from app.models import ProcessingJob, SourceDocument
from app.schemas.enums import ScanStatus, WorkflowStatus
from app.services.clamav import ClamAVScanner, rejection_message_for_scan
from app.services.outbox import enqueue_outbox_event
from app.services.s3 import S3StorageService
from app.services.source_formats import resolve_upload_mime


def _task_size_bytes(settings: Settings) -> int:
    """Суммарный лимит размера задачи в байтах."""
    return settings.max_task_size_gib * 1024 * 1024 * 1024


def _task_size_error(settings: Settings) -> AppError:
    """Ошибка превышения суммарного лимита размера задачи."""
    return AppError(
        code=UploadErrorCode.TASK_SIZE_EXCEEDED.value,
        message=(
            f"Превышен суммарный лимит размера файлов в задаче ({settings.max_task_size_gib} ГБ). "
            "Уменьшите состав загрузки."
        ),
        category=ErrorCategory.UPLOAD_VALIDATION,
        http_status=413,
        retryable=False,
    )


def ensure_job_accepts_upload(
    session: Session,
    job: ProcessingJob,
    settings: Settings,
    *,
    additional_bytes: int = 0,
) -> None:
    """Проверяет, что задача не отменена и не превышены лимиты числа файлов и суммы размеров.

    `additional_bytes` — размер нового файла: перед созданием сессии загрузки его ещё нет
    среди SourceDocument, но суммарный лимит задачи нужно проверить заранее.
    """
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
    total_bytes = session.execute(
        select(func.coalesce(func.sum(SourceDocument.size_bytes), 0)).where(SourceDocument.processing_job_id == job.id)
    ).scalar_one()
    if int(total_bytes or 0) + max(int(additional_bytes), 0) > _task_size_bytes(settings):
        raise _task_size_error(settings)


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
    if len(data) > _task_size_bytes(settings):
        raise _task_size_error(settings)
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


def _existing_source_by_sha(
    session: Session,
    *,
    job_id: UUID,
    content_sha256: str,
) -> SourceDocument | None:
    """Ищет уже принятый SourceDocument с тем же SHA в задаче (version=1)."""
    return session.execute(
        select(SourceDocument).where(
            SourceDocument.processing_job_id == job_id,
            SourceDocument.content_sha256 == content_sha256,
            SourceDocument.version == 1,
        )
    ).scalar_one_or_none()


def _reuse_existing_source_document(
    session: Session,
    job: ProcessingJob,
    existing: SourceDocument,
    *,
    scan_status: ScanStatus,
    limit_reason: str | None = None,
) -> SourceDocument:
    """Идемпотентный повтор той же загрузки: возвращает уже известный документ."""
    if scan_status != ScanStatus.CLEAN and existing.scan_status != ScanStatus.CLEAN.value:
        raise AppError(
            code=scan_status.value,
            message=rejection_message_for_scan(scan_status, limit_reason),
            category=ErrorCategory.UPLOAD_VALIDATION,
            http_status=422,
            retryable=False,
        )
    job.workflow_status = WorkflowStatus.PROCESSING.value
    session.commit()
    session.refresh(existing)
    return existing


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
    if job.workflow_status == WorkflowStatus.CANCELLED.value:
        raise AppError(
            code="JOB_CANCELLED",
            message="Обработка отменена.",
            category=ErrorCategory.BUSINESS_VALIDATION,
            http_status=409,
            retryable=False,
        )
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
    scan_result = scanner.scan_bytes_detailed(payload)
    scan_status = scan_result.status
    limit_reason = scan_result.limit_reason
    verified_version = stored.version_id if scan_status == ScanStatus.CLEAN else None

    existing = _existing_source_by_sha(
        session,
        job_id=job.id,
        content_sha256=stored.content_sha256,
    )
    if existing is not None:
        # Повтор Telegram-отправки / HTTP retry того же содержимого — без UniqueViolation.
        return _reuse_existing_source_document(
            session, job, existing, scan_status=scan_status, limit_reason=limit_reason
        )

    ensure_job_accepts_upload(session, job, settings, additional_bytes=stored.size_bytes)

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
    try:
        with session.begin_nested():
            session.add(document)
            session.flush()
    except IntegrityError:
        raced = _existing_source_by_sha(
            session,
            job_id=job.id,
            content_sha256=stored.content_sha256,
        )
        if raced is None:
            raise
        return _reuse_existing_source_document(session, job, raced, scan_status=scan_status, limit_reason=limit_reason)

    if scan_status != ScanStatus.CLEAN:
        session.commit()
        raise AppError(
            code=scan_status.value,
            message=rejection_message_for_scan(scan_status, limit_reason),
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
    # Telegram/Mini App могут докладывать файлы в уже идущую задачу — ждём все SourceDocument.
    files_count = int(
        session.execute(
            select(func.count()).select_from(SourceDocument).where(SourceDocument.processing_job_id == job.id)
        ).scalar_one()
        or 0
    )
    snap = dict(job.settings_snapshot or {})
    snap["expected_files"] = max(int(snap.get("expected_files") or 0), files_count)
    job.settings_snapshot = snap
    job.workflow_status = WorkflowStatus.PROCESSING.value
    session.commit()
    session.refresh(document)
    return document
