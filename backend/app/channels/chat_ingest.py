"""Приём текста и файлов из Telegram-чата в общий upload/pipeline путь."""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.channels.telegram_adapter import TelegramAdapter
from app.config import Settings
from app.models import ProcessingJob, SourceDocument
from app.services.s3 import S3StorageService
from app.services.upload_finalize import finalize_quarantine_object, put_bytes_to_quarantine


@dataclass(frozen=True, slots=True)
class IngestResult:
    """Результат приёма источника из чата."""

    job: ProcessingJob
    document: SourceDocument


def create_or_reuse_job(
    session: Session,
    settings: Settings,
    *,
    update_id: int,
    external_user_id: str,
    task_description: str | None = None,
) -> ProcessingJob:
    """Создаёт ProcessingJob с идемпотентностью telegram update_id."""
    adapter = TelegramAdapter(settings)
    return adapter.create_job_from_update(
        session,
        update_id=update_id,
        external_user_id=external_user_id,
        task_description=task_description,
    )


def ingest_text_as_document(
    session: Session,
    settings: Settings,
    *,
    job: ProcessingJob,
    text: str,
    filename: str = "chat_message.txt",
    storage: S3StorageService | None = None,
) -> SourceDocument:
    """Кладёт UTF-8 текст в quarantine и допускает как SourceDocument."""
    data = text.encode("utf-8")
    storage = storage or S3StorageService(settings)
    object_key, mime = put_bytes_to_quarantine(
        storage,
        settings,
        job_id=job.id,
        filename=filename,
        data=data,
        content_type="text/plain",
    )
    # Снимок статуса для notifier: вид входа влияет на подписи в чате.
    snap = dict(job.settings_snapshot or {})
    snap["telegram_chat_ingest"] = True
    snap["telegram_ingest_kind"] = "text"
    job.settings_snapshot = snap
    session.flush()
    return finalize_quarantine_object(
        session,
        settings,
        job=job,
        object_key=object_key,
        filename=filename,
        declared_mime_type=mime,
        expected_size_bytes=len(data),
        storage=storage,
    )


def ingest_file_bytes(
    session: Session,
    settings: Settings,
    *,
    job: ProcessingJob,
    data: bytes,
    filename: str,
    content_type: str | None,
    storage: S3StorageService | None = None,
) -> SourceDocument:
    """Кладёт байты файла из Telegram в quarantine и допускает в pipeline."""
    storage = storage or S3StorageService(settings)
    object_key, mime = put_bytes_to_quarantine(
        storage,
        settings,
        job_id=job.id,
        filename=filename,
        data=data,
        content_type=content_type or "application/octet-stream",
    )
    snap = dict(job.settings_snapshot or {})
    snap["telegram_chat_ingest"] = True
    snap["telegram_ingest_kind"] = "file"
    job.settings_snapshot = snap
    session.flush()
    return finalize_quarantine_object(
        session,
        settings,
        job=job,
        object_key=object_key,
        filename=filename,
        declared_mime_type=mime,
        expected_size_bytes=len(data),
        storage=storage,
    )


def file_too_large_for_bot(settings: Settings, size_bytes: int | None) -> bool:
    """True, если файл нельзя скачать через Bot API getFile или больше лимита приложения."""
    if size_bytes is None or size_bytes <= 0:
        return True
    bot_limit = settings.telegram_bot_download_limit_mib * 1024 * 1024
    app_limit = settings.max_file_size_mib * 1024 * 1024
    return size_bytes > bot_limit or size_bytes > app_limit


def job_exceeds_task_size(
    session: Session,
    settings: Settings,
    *,
    job_id: UUID,
    additional_bytes: int,
) -> bool:
    """True, если сумма размеров уже принятых файлов задачи и нового файла больше лимита."""
    total_bytes = session.execute(
        select(func.coalesce(func.sum(SourceDocument.size_bytes), 0)).where(SourceDocument.processing_job_id == job_id)
    ).scalar_one()
    return int(total_bytes or 0) + max(int(additional_bytes), 0) > settings.max_task_size_gib * 1024 * 1024 * 1024


def get_owned_job(session: Session, job_id: UUID, external_user_id: str) -> ProcessingJob | None:
    """Возвращает job только если он принадлежит пользователю Telegram."""
    job = session.get(ProcessingJob, job_id)
    if job is None:
        return None
    if job.external_user_id and job.external_user_id != external_user_id:
        return None
    return job
