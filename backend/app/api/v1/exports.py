"""Маршруты универсального экспорта ExportArtifact (JSON/CSV) для аудита и диагностики (Этап 6)."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.deps import get_sync_session
from app.errors import AppError, ErrorCategory
from app.export.mapping import (
    ListingMapping,
    MappingValidationError,
    find_mapping_file,
    load_mapping,
)
from app.export.service import (
    ExportContext,
    ExportService,
    FxRateSnapshot,
    S3ExportStorage,
    export_card_from_orm,
)
from app.models import ExportArtifact, ProcessingJob, ProductCard
from app.services.s3 import S3StorageService

router = APIRouter(prefix="/exports", tags=["exports"])

DEFAULT_MAPPING_CODE = "default_ebay_sandbox"


class ExportCreateRequest(BaseModel):
    """Запрос на (пере)выпуск артефактов экспорта задачи."""

    model_config = ConfigDict(extra="forbid")

    job_id: UUID
    mapping_code: str = Field(default=DEFAULT_MAPPING_CODE, min_length=1, max_length=128)
    locale: str | None = Field(default=None, max_length=16)
    currency_code: str | None = Field(default=None, min_length=3, max_length=3)
    approved_only: bool = False
    fx_rates: list[FxRateSnapshot] = Field(default_factory=list)


class ExportArtifactResponse(BaseModel):
    """Метаданные сохранённого артефакта экспорта."""

    id: UUID
    processing_job_id: UUID
    template_code: str
    template_version: str | None
    template_fingerprint: str | None
    format: str
    storage_key: str
    content_sha256: str
    locale: str | None
    currency_code: str | None
    metadata: dict[str, Any]
    created_at: datetime | None = None
    reused: bool = False


class ExportCreateResponse(BaseModel):
    """Результат создания экспорта: артефакты и признак полного переиспользования."""

    job_id: UUID
    artifacts: list[ExportArtifactResponse]
    reused: bool


class ExportDownloadResponse(BaseModel):
    """Метаданные для скачивания: временная ссылка и контрольная сумма для проверки целостности."""

    artifact_id: UUID
    format: str
    content_sha256: str
    download_url: str


def get_export_storage(settings: Settings = Depends(get_settings)) -> S3ExportStorage:
    """Хранилище артефактов экспорта (бакет постоянного хранилища)."""
    return S3ExportStorage(S3StorageService(settings), settings.s3_storage_bucket)


def _mapping_dirs(settings: Settings) -> list[Path]:
    """Каталоги поиска mapping: настройка, смонтированный /app/configs, каталог репозитория."""
    dirs: list[Path] = []
    if settings.export_mappings_dir:
        dirs.append(Path(settings.export_mappings_dir))
    dirs.append(Path("/app/configs/marketplace_mappings"))
    dirs.append(Path(__file__).resolve().parents[4] / "configs" / "marketplace_mappings")
    return dirs


def _load_mapping(settings: Settings, code: str) -> ListingMapping:
    """Находит и валидирует mapping по коду; ошибки переводятся в AppError."""
    path = find_mapping_file(code, _mapping_dirs(settings))
    if path is None:
        raise AppError(
            code="MAPPING_NOT_FOUND",
            message="Шаблон marketplace mapping не найден.",
            category=ErrorCategory.BUSINESS_VALIDATION,
            http_status=404,
        )
    try:
        return load_mapping(path)
    except MappingValidationError as exc:
        raise AppError(
            code="MAPPING_INVALID",
            message=str(exc),
            category=ErrorCategory.SCHEMA_VALIDATION,
            http_status=422,
        ) from exc


def _to_response(artifact: ExportArtifact, *, reused: bool = False) -> ExportArtifactResponse:
    return ExportArtifactResponse(
        id=artifact.id,
        processing_job_id=artifact.processing_job_id,
        template_code=artifact.template_code,
        template_version=artifact.template_version,
        template_fingerprint=artifact.template_fingerprint,
        format=artifact.format,
        storage_key=artifact.storage_key,
        content_sha256=artifact.content_sha256,
        locale=artifact.locale,
        currency_code=artifact.currency_code,
        metadata=artifact.metadata_json,
        created_at=artifact.created_at,
        reused=reused,
    )


def _get_artifact(session: Session, artifact_id: UUID) -> ExportArtifact:
    artifact = session.get(ExportArtifact, artifact_id)
    if artifact is None:
        raise AppError(
            code="EXPORT_ARTIFACT_NOT_FOUND",
            message="Артефакт экспорта не найден.",
            category=ErrorCategory.BUSINESS_VALIDATION,
            http_status=404,
        )
    return artifact


@router.post("", response_model=ExportCreateResponse)
def create_export(
    body: ExportCreateRequest,
    response: Response,
    session: Session = Depends(get_sync_session),
    settings: Settings = Depends(get_settings),
    storage: S3ExportStorage = Depends(get_export_storage),
) -> ExportCreateResponse:
    """Строит JSON и CSV по последним версиям карточек задачи; повторный вызов идемпотентен."""
    job = session.get(ProcessingJob, body.job_id)
    if job is None:
        raise AppError(
            code="JOB_NOT_FOUND",
            message="Задача не найдена.",
            category=ErrorCategory.BUSINESS_VALIDATION,
            http_status=404,
        )
    mapping = _load_mapping(settings, body.mapping_code)
    rows = (
        session.execute(
            select(ProductCard).where(ProductCard.processing_job_id == job.id, ProductCard.is_latest.is_(True))
        )
        .scalars()
        .all()
    )
    if not rows:
        raise AppError(
            code="EXPORT_NO_CARDS",
            message="В задаче нет карточек для экспорта.",
            category=ErrorCategory.BUSINESS_VALIDATION,
            http_status=409,
        )
    context = ExportContext(
        locale=body.locale,
        currency_code=body.currency_code,
        fx_rates=tuple(body.fx_rates),
        approved_only=body.approved_only,
    )
    service = ExportService(storage)
    results = service.export(session, job, [export_card_from_orm(row) for row in rows], mapping, context)
    session.commit()
    all_reused = all(r.reused for r in results)
    response.status_code = 200 if all_reused else 201
    return ExportCreateResponse(
        job_id=job.id,
        artifacts=[_to_response(r.artifact, reused=r.reused) for r in results],
        reused=all_reused,
    )


@router.get("", response_model=list[ExportArtifactResponse])
def list_exports(job_id: UUID, session: Session = Depends(get_sync_session)) -> list[ExportArtifactResponse]:
    """Список артефактов экспорта задачи от новых к старым."""
    rows = (
        session.execute(
            select(ExportArtifact)
            .where(ExportArtifact.processing_job_id == job_id)
            .order_by(ExportArtifact.created_at.desc(), ExportArtifact.format)
        )
        .scalars()
        .all()
    )
    return [_to_response(row) for row in rows]


@router.get("/{artifact_id}", response_model=ExportArtifactResponse)
def get_export(artifact_id: UUID, session: Session = Depends(get_sync_session)) -> ExportArtifactResponse:
    """Метаданные одного артефакта."""
    return _to_response(_get_artifact(session, artifact_id))


@router.get("/{artifact_id}/download", response_model=ExportDownloadResponse)
def download_export(
    artifact_id: UUID,
    session: Session = Depends(get_sync_session),
    storage: S3ExportStorage = Depends(get_export_storage),
) -> ExportDownloadResponse:
    """Возвращает временную ссылку и SHA-256 артефакта для проверки целостности после скачивания."""
    artifact = _get_artifact(session, artifact_id)
    return ExportDownloadResponse(
        artifact_id=artifact.id,
        format=artifact.format,
        content_sha256=artifact.content_sha256,
        download_url=ExportService(storage).download_url(artifact),
    )
