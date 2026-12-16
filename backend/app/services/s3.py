"""S3 quarantine: pre-signed загрузка, VersionId и серверная валидация."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
from typing import Any
from urllib.parse import quote
import uuid

import boto3
from botocore.client import BaseClient
from botocore.exceptions import ClientError

from app.config import Settings
from app.errors import AppError, ErrorCategory, UploadErrorCode
from app.services.mime_sniff import sniff_format


def ascii_safe_s3_metadata(metadata: dict[str, str] | None) -> dict[str, str]:
    """Кодирует значения user-metadata в ASCII: boto3/S3 допускают только ASCII в HTTP-заголовках."""
    if not metadata:
        return {}
    encoded: dict[str, str] = {}
    for key, value in metadata.items():
        try:
            value.encode("ascii")
        except UnicodeEncodeError:
            encoded[key] = quote(value, safe="")
        else:
            encoded[key] = value
    return encoded


@dataclass(slots=True)
class UploadSessionInfo:
    """Сессия прямой загрузки в quarantine prefix."""

    upload_session_id: str
    object_key: str
    bucket: str
    upload_url: str
    headers: dict[str, str]
    multipart: bool
    upload_id: str | None = None


@dataclass(slots=True)
class StoredObjectInfo:
    """Метаданные объекта после загрузки в quarantine."""

    bucket: str
    key: str
    version_id: str | None
    etag: str | None
    size_bytes: int
    content_sha256: str
    detected_format: str
    detected_mime: str


class S3StorageService:
    """Клиент S3-совместимого хранилища для quarantine и verified чтения."""

    def __init__(self, settings: Settings, client: BaseClient | None = None) -> None:
        self._settings = settings
        if client is not None:
            # Тесты/инъекция: один клиент и для API, и для pre-sign.
            self._client = client
            self._presign_client = client
        else:
            common = {
                "region_name": settings.s3_region,
                "aws_access_key_id": settings.s3_access_key,
                "aws_secret_access_key": settings.s3_secret_key,
            }
            # Внутренний endpoint (Docker DNS) — put/get/multipart create.
            self._client = boto3.client("s3", endpoint_url=settings.s3_endpoint_url, **common)
            # Публичный endpoint — pre-sign для браузера (host входит в SigV4).
            self._presign_client = boto3.client(
                "s3",
                endpoint_url=settings.s3_public_endpoint_url,
                **common,
            )

    def ensure_buckets(self) -> None:
        """Идемпотентно создаёт quarantine/storage buckets."""
        for bucket in (self._settings.s3_quarantine_bucket, self._settings.s3_storage_bucket):
            try:
                self._client.head_bucket(Bucket=bucket)
            except Exception:
                self._client.create_bucket(Bucket=bucket)
        # Без versioning у объектов нет VersionId, и допуск «только verified VersionId» не работает.
        self._client.put_bucket_versioning(
            Bucket=self._settings.s3_quarantine_bucket,
            VersioningConfiguration={"Status": "Enabled"},
        )
        self._ensure_source_retention_lifecycle()

    def _ensure_source_retention_lifecycle(self) -> None:
        """Настраивает TTL-удаление загруженных исходников в S3 по lifecycle-правилу."""
        retention_days = self._settings.s3_source_retention_days
        if retention_days <= 0:
            return
        try:
            self._client.put_bucket_lifecycle_configuration(
                Bucket=self._settings.s3_quarantine_bucket,
                LifecycleConfiguration={
                    "Rules": [
                        {
                            "ID": "expire-source-uploads",
                            "Filter": {"Prefix": "quarantine/"},
                            "Status": "Enabled",
                            "Expiration": {"Days": retention_days},
                            "NoncurrentVersionExpiration": {"NoncurrentDays": retention_days},
                        }
                    ]
                },
            )
        except Exception:
            # Некоторые S3-совместимые хранилища или локальные эмуляторы могут не поддерживать lifecycle.
            return

    def create_upload_session(
        self,
        *,
        job_id: str,
        filename: str,
        content_type: str,
        size_bytes: int,
    ) -> UploadSessionInfo:
        """Создаёт уникальный ключ quarantine и pre-signed PUT / multipart."""
        max_bytes = self._settings.max_file_size_mib * 1024 * 1024
        if size_bytes <= 0 or size_bytes > max_bytes:
            raise AppError(
                code=UploadErrorCode.FILE_TOO_LARGE.value,
                message="Размер файла вне допустимого диапазона.",
                category=ErrorCategory.UPLOAD_VALIDATION,
                http_status=413,
                retryable=False,
            )

        session_id = str(uuid.uuid4())
        safe_name = filename.replace("/", "_").replace("\\", "_")
        object_key = f"quarantine/{job_id}/{session_id}/{safe_name}"
        threshold = self._settings.multipart_threshold_mib * 1024 * 1024
        multipart = size_bytes >= threshold

        if multipart:
            created = self._client.create_multipart_upload(
                Bucket=self._settings.s3_quarantine_bucket,
                Key=object_key,
                ContentType=content_type,
            )
            return UploadSessionInfo(
                upload_session_id=session_id,
                object_key=object_key,
                bucket=self._settings.s3_quarantine_bucket,
                upload_url="",
                headers={"Content-Type": content_type},
                multipart=True,
                upload_id=created["UploadId"],
            )

        url = self._presign_client.generate_presigned_url(
            "put_object",
            Params={
                "Bucket": self._settings.s3_quarantine_bucket,
                "Key": object_key,
                "ContentType": content_type,
            },
            ExpiresIn=self._settings.s3_presigned_ttl_seconds,
        )
        return UploadSessionInfo(
            upload_session_id=session_id,
            object_key=object_key,
            bucket=self._settings.s3_quarantine_bucket,
            upload_url=url,
            headers={"Content-Type": content_type},
            multipart=False,
        )

    def presign_multipart_part(self, *, key: str, upload_id: str, part_number: int) -> tuple[str, dict[str, str]]:
        """Pre-signed PUT URL для части multipart-загрузки."""
        url = self._presign_client.generate_presigned_url(
            "upload_part",
            Params={
                "Bucket": self._settings.s3_quarantine_bucket,
                "Key": key,
                "UploadId": upload_id,
                "PartNumber": part_number,
            },
            ExpiresIn=self._settings.s3_presigned_ttl_seconds,
        )
        return url, {}

    def complete_multipart_upload(
        self,
        *,
        key: str,
        upload_id: str,
        parts: list[dict[str, Any]],
    ) -> None:
        """Завершает multipart upload после загрузки всех частей."""
        sorted_parts = sorted(parts, key=lambda item: int(item["part_number"]))
        self._client.complete_multipart_upload(
            Bucket=self._settings.s3_quarantine_bucket,
            Key=key,
            UploadId=upload_id,
            MultipartUpload={
                "Parts": [{"ETag": str(part["etag"]), "PartNumber": int(part["part_number"])} for part in sorted_parts]
            },
        )

    def head_object(self, *, bucket: str, key: str) -> dict[str, Any]:
        """Читает метаданные объекта, включая VersionId при поддержке."""
        return self._client.head_object(Bucket=bucket, Key=key)

    def put_object_bytes(
        self,
        *,
        bucket: str,
        key: str,
        data: bytes,
        content_type: str,
        metadata: dict[str, str] | None = None,
    ) -> None:
        """Записывает объект целиком; сбой хранилища превращается в повторяемую ошибку STORAGE_ERROR."""
        try:
            self._client.put_object(
                Bucket=bucket,
                Key=key,
                Body=data,
                ContentType=content_type,
                Metadata=ascii_safe_s3_metadata(metadata),
            )
        except Exception as exc:
            raise AppError(
                code=UploadErrorCode.STORAGE_ERROR.value,
                message="Не удалось записать объект в хранилище.",
                category=ErrorCategory.INFRASTRUCTURE,
                http_status=503,
                retryable=True,
            ) from exc

    def presigned_get_url(
        self,
        *,
        bucket: str,
        key: str,
        content_disposition: str | None = None,
        content_type: str | None = None,
    ) -> str:
        """Формирует временную ссылку на скачивание объекта.

        ``content_disposition``/``content_type`` подписываются как response-оверрайды: браузер
        получает ``attachment`` и имя файла, а не открывает JSON/CSV прямо на странице.
        """
        params: dict[str, str] = {"Bucket": bucket, "Key": key}
        if content_disposition:
            params["ResponseContentDisposition"] = content_disposition
        if content_type:
            params["ResponseContentType"] = content_type
        return self._presign_client.generate_presigned_url(
            "get_object",
            Params=params,
            ExpiresIn=self._settings.s3_presigned_ttl_seconds,
        )

    def get_object_bytes(self, *, bucket: str, key: str, version_id: str | None = None) -> bytes:
        """Скачивает объект; при наличии version_id читает только эту версию."""
        params: dict[str, Any] = {"Bucket": bucket, "Key": key}
        if version_id:
            params["VersionId"] = version_id
        response = self._client.get_object(**params)
        return response["Body"].read()

    def validate_quarantine_object(
        self,
        *,
        key: str,
        declared_mime: str | None,
        expected_size: int | None = None,
        filename: str | None = None,
    ) -> StoredObjectInfo:
        """Проверяет размер/сигнатуру и фиксирует VersionId + SHA-256."""
        try:
            head = self.head_object(bucket=self._settings.s3_quarantine_bucket, key=key)
        except ClientError as exc:
            status = int(exc.response.get("ResponseMetadata", {}).get("HTTPStatusCode") or 0)
            if status in (403, 404):
                raise AppError(
                    code=UploadErrorCode.INVALID_FILE.value,
                    message="Загруженный объект не найден в хранилище: повторите загрузку файла.",
                    category=ErrorCategory.UPLOAD_VALIDATION,
                    http_status=400,
                    retryable=True,
                ) from exc
            raise
        size_bytes = int(head.get("ContentLength") or 0)
        if expected_size is not None and size_bytes != expected_size:
            raise AppError(
                code=UploadErrorCode.CHECKSUM_MISMATCH.value,
                message="Размер загруженного объекта не совпадает с заявленным.",
                category=ErrorCategory.UPLOAD_VALIDATION,
                http_status=400,
                retryable=False,
            )
        max_bytes = self._settings.max_file_size_mib * 1024 * 1024
        if size_bytes > max_bytes:
            raise AppError(
                code=UploadErrorCode.FILE_TOO_LARGE.value,
                message="Загруженный объект превышает лимит.",
                category=ErrorCategory.UPLOAD_VALIDATION,
                http_status=413,
                retryable=False,
            )

        version_id = head.get("VersionId")
        payload = self.get_object_bytes(
            bucket=self._settings.s3_quarantine_bucket,
            key=key,
            version_id=version_id,
        )
        # filename уточняет TXT/CSV и подтип OOXML, если MIME пуст.
        detected_format, detected_mime = sniff_format(payload, declared_mime, filename=filename)
        digest = hashlib.sha256(payload).hexdigest()
        return StoredObjectInfo(
            bucket=self._settings.s3_quarantine_bucket,
            key=key,
            version_id=version_id,
            etag=head.get("ETag"),
            size_bytes=size_bytes,
            content_sha256=digest,
            detected_format=detected_format,
            detected_mime=detected_mime,
        )
