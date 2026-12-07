"""Export Service: группировка карточек по категориям, JSON/CSV и сохранение ExportArtifact в S3.

`ExportArtifact` нужен для аудита и диагностики, а не заменяет публикацию через MarketplaceAdapter.
Содержимое артефактов детерминировано (нет времени и случайных значений), поэтому повторный экспорт
тех же карточек даёт тот же SHA-256 и не создаёт дубликатов в хранилище и БД.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
import csv
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
import io
import json
from typing import Any, Protocol
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.errors import AppError, ErrorCategory
from app.export.checksum import sha256_hex
from app.export.mapping import UNCLASSIFIED, ExportCard, ListingMapping, apply_mapping
from app.models import ExportArtifact, ProductCard
from app.services.s3 import S3StorageService

EXPORT_SCHEMA = "mpa.export/1"
CSV_CONTENT_TYPE = "text/csv; charset=utf-8"
JSON_CONTENT_TYPE = "application/json; charset=utf-8"

# Символы, с которых табличные редакторы начинают вычислять формулу (OWASP CSV Injection)
_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r", "\n")
_CSV_BASE_COLUMNS = (
    "group",
    "external_category_id",
    "card_id",
    "card_version",
    "card_fingerprint",
    "approval_status",
    "ready",
    "issues",
)


def csv_safe(value: object) -> str:
    """Приводит значение к строке ячейки CSV, безопасной от formula injection.

    Строки, начинающиеся (после пробелов) с `=`, `+`, `-`, `@`, табуляции или перевода строки,
    получают префикс `'`. Типизированные числа не меняются: их строковая форма не содержит формул.
    """
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int | float | Decimal):
        return str(value)
    text = str(value)
    if text.lstrip(" ").startswith(_FORMULA_PREFIXES):
        return "'" + text
    return text


class FxRateSnapshot(BaseModel):
    """Снимок курса валюты на момент экспорта (метаданные, не влияют на расчёты цен)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    base_currency: str = Field(min_length=3, max_length=3)
    quote_currency: str = Field(min_length=3, max_length=3)
    rate: str
    as_of: str = Field(min_length=1, max_length=64)
    source: str = Field(min_length=1, max_length=128)

    @field_validator("base_currency", "quote_currency")
    @classmethod
    def _currency_upper(cls, value: str) -> str:
        """Валюта ISO 4217 в верхнем регистре."""
        if not value.isalpha():
            raise ValueError("код валюты должен состоять из 3 букв")
        return value.upper()

    @field_validator("rate", mode="before")
    @classmethod
    def _rate_positive(cls, value: object) -> str:
        """Курс — положительное конечное число; хранится нормализованной строкой без экспоненты."""
        try:
            parsed = Decimal(str(value))
        except InvalidOperation as exc:
            raise ValueError(f"некорректный курс: {value!r}") from exc
        if not parsed.is_finite() or parsed <= 0:
            raise ValueError(f"курс должен быть положительным: {value!r}")
        return format(parsed.normalize(), "f")

    def to_dict(self) -> dict[str, str]:
        """JSON-представление курса."""
        return self.model_dump()


@dataclass(frozen=True, slots=True)
class ExportContext:
    """Локаль, валюта и курсы, фиксируемые в метаданных экспорта."""

    locale: str | None = None
    currency_code: str | None = None
    fx_rates: tuple[FxRateSnapshot, ...] = ()
    approved_only: bool = False


@dataclass(frozen=True, slots=True)
class BuiltArtifact:
    """Результат сборки артефакта до записи в хранилище."""

    format: str
    content_type: str
    content: bytes
    sha256: str
    template_code: str
    template_version: str
    template_fingerprint: str
    locale: str
    currency_code: str
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def extension(self) -> str:
        """Расширение файла артефакта."""
        return self.format.lower()


class ExportStorage(Protocol):
    """Хранилище артефактов экспорта."""

    def put_bytes(self, *, key: str, data: bytes, content_type: str, sha256: str) -> None:
        """Записывает объект; повторная запись того же ключа с теми же байтами безопасна."""
        ...

    def download_url(self, *, key: str) -> str:
        """Временная ссылка на скачивание."""
        ...


class S3ExportStorage:
    """Адаптер S3StorageService для артефактов экспорта (бакет постоянного хранилища)."""

    def __init__(self, s3: S3StorageService, bucket: str) -> None:
        self._s3 = s3
        self._bucket = bucket

    def put_bytes(self, *, key: str, data: bytes, content_type: str, sha256: str) -> None:
        """Записывает артефакт с SHA-256 в пользовательских метаданных объекта."""
        self._s3.put_object_bytes(
            bucket=self._bucket,
            key=key,
            data=data,
            content_type=content_type,
            metadata={"sha256": sha256},
        )

    def download_url(self, *, key: str) -> str:
        """Pre-signed GET-ссылка."""
        return self._s3.presigned_get_url(bucket=self._bucket, key=key)


@dataclass(frozen=True, slots=True)
class ExportResult:
    """Артефакт ORM и признак повторного использования уже сохранённого."""

    artifact: ExportArtifact
    reused: bool


def export_card_from_orm(card: ProductCard) -> ExportCard:
    """Преобразует ORM-версию ProductCard (с локалями) в неизменяемое представление для экспорта."""
    locales: dict[str, dict[str, Any]] = {}
    for item in card.locales:
        locales[item.locale] = {**item.fields, "title": item.title, "description": item.description}
    return ExportCard(
        card_id=card.card_id,
        version=card.version,
        fingerprint=card.fingerprint,
        approval_status=card.approval_status,
        category_code=card.category_code,
        category_path=card.category_path,
        payload=card.payload,
        locales=locales,
    )


def _json_bytes(data: Any) -> bytes:
    """Детерминированная сериализация JSON с переводом строки в конце."""
    return (json.dumps(data, sort_keys=True, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def _latest_cards(cards: Iterable[ExportCard]) -> list[ExportCard]:
    """Для каждого card_id оставляет максимальную версию (повторная подача устаревших версий безвредна)."""
    latest: dict[UUID, ExportCard] = {}
    for card in cards:
        current = latest.get(card.card_id)
        if current is None or card.version > current.version:
            latest[card.card_id] = card
    return list(latest.values())


def _group_items(items: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """Группирует элементы payload по категориям; порядок уже задан apply_mapping (UNCLASSIFIED последней)."""
    groups: list[dict[str, Any]] = []
    index: dict[str, dict[str, Any]] = {}
    for item in items:
        name = item["group"]
        group = index.get(name)
        if group is None:
            group = {
                "category": name,
                "external_category_id": item["external_category_id"],
                "card_count": 0,
                "items": [],
            }
            index[name] = group
            groups.append(group)
        group["items"].append(item)
        group["card_count"] += 1
    return groups


def _csv_bytes(payload: dict[str, Any], targets: Sequence[str]) -> bytes:
    """CSV (UTF-8 с BOM для Excel), все ячейки проходят csv_safe."""
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, lineterminator="\r\n", quoting=csv.QUOTE_MINIMAL)
    writer.writerow([csv_safe(c) for c in (*_CSV_BASE_COLUMNS, *targets)])
    for item in payload["items"]:
        issues = "; ".join(f"{i['code']}:{i['field']}" for i in item["issues"])
        row = [
            item["group"],
            item["external_category_id"],
            item["card_id"],
            item["card_version"],
            item["card_fingerprint"],
            item["approval_status"],
            item["ready"],
            issues,
            *(item["listing"].get(t) for t in targets),
        ]
        writer.writerow([csv_safe(cell) for cell in row])
    return b"\xef\xbb\xbf" + buffer.getvalue().encode("utf-8")


class ExportService:
    """Сборка и (идемпотентное) сохранение артефактов экспорта JSON/CSV."""

    def __init__(self, storage: ExportStorage | None = None) -> None:
        self._storage = storage

    def build_artifacts(
        self,
        job: Any,
        cards: Iterable[ExportCard],
        mapping: ListingMapping,
        context: ExportContext | None = None,
    ) -> list[BuiltArtifact]:
        """Строит JSON и CSV; результат зависит только от job.id, карточек, mapping и контекста."""
        ctx = context or ExportContext()
        selected = _latest_cards(cards)
        if ctx.approved_only:
            selected = [c for c in selected if c.approval_status == "APPROVED"]

        payload = apply_mapping(mapping, selected, locale=ctx.locale, currency_code=ctx.currency_code)
        groups = _group_items(payload["items"])
        group_counts = {g["category"]: g["card_count"] for g in groups}
        fx_rates = [rate.to_dict() for rate in sorted(ctx.fx_rates, key=lambda r: (r.base_currency, r.quote_currency))]
        meta: dict[str, Any] = {
            "card_count": len(payload["items"]),
            "ready_count": sum(1 for i in payload["items"] if i["ready"]),
            "group_counts": group_counts,
            "has_unclassified": UNCLASSIFIED in group_counts,
            "approved_only": ctx.approved_only,
            "fx_rates": fx_rates,
            "mapping": mapping.descriptor(),
        }
        document = {
            "schema": EXPORT_SCHEMA,
            "job_id": str(job.id),
            "mapping": mapping.descriptor(),
            "locale": payload["locale"],
            "currency_code": payload["currency_code"],
            "fx_rates": fx_rates,
            "card_count": meta["card_count"],
            "groups": groups,
        }
        targets = [rule.target for rule in mapping.config.fields]
        contents = (
            ("JSON", JSON_CONTENT_TYPE, _json_bytes(document)),
            ("CSV", CSV_CONTENT_TYPE, _csv_bytes(payload, targets)),
        )
        return [
            BuiltArtifact(
                format=fmt,
                content_type=content_type,
                content=content,
                sha256=sha256_hex(content),
                template_code=mapping.code,
                template_version=mapping.version,
                template_fingerprint=mapping.fingerprint,
                locale=payload["locale"],
                currency_code=payload["currency_code"],
                metadata={**meta, "content_type": content_type, "size_bytes": len(content)},
            )
            for fmt, content_type, content in contents
        ]

    @staticmethod
    def storage_key(job_id: UUID, built: BuiltArtifact) -> str:
        """Контент-адресуемый ключ: повторная запись тех же байтов перезаписывает идентичный объект."""
        return f"exports/{job_id}/{built.template_code}/{built.template_version}/{built.sha256}.{built.extension}"

    def persist_artifacts(self, session: Session, job: Any, built: Sequence[BuiltArtifact]) -> list[ExportResult]:
        """Сохраняет артефакты в S3 и БД; уже сохранённые с тем же SHA-256 переиспользуются без записи."""
        if self._storage is None:
            raise AppError(
                code="EXPORT_STORAGE_NOT_CONFIGURED",
                message="Хранилище артефактов экспорта не настроено.",
                category=ErrorCategory.INFRASTRUCTURE,
                http_status=500,
                retryable=False,
            )
        results: list[ExportResult] = []
        for item in built:
            existing = session.execute(
                select(ExportArtifact).where(
                    ExportArtifact.processing_job_id == job.id,
                    ExportArtifact.template_code == item.template_code,
                    ExportArtifact.template_fingerprint == item.template_fingerprint,
                    ExportArtifact.format == item.format,
                    ExportArtifact.content_sha256 == item.sha256,
                )
            ).scalar_one_or_none()
            if existing is not None:
                results.append(ExportResult(existing, reused=True))
                continue
            key = self.storage_key(job.id, item)
            # Сначала объект, потом строка БД: при сбое между шагами повтор безопасно перезапишет тот же ключ
            self._storage.put_bytes(key=key, data=item.content, content_type=item.content_type, sha256=item.sha256)
            row = ExportArtifact(
                processing_job_id=job.id,
                template_code=item.template_code,
                template_version=item.template_version,
                template_fingerprint=item.template_fingerprint,
                format=item.format,
                storage_key=key,
                content_sha256=item.sha256,
                locale=item.locale,
                currency_code=item.currency_code,
                metadata_json=item.metadata,
            )
            session.add(row)
            session.flush()
            results.append(ExportResult(row, reused=False))
        return results

    def export(
        self,
        session: Session,
        job: Any,
        cards: Iterable[ExportCard],
        mapping: ListingMapping,
        context: ExportContext | None = None,
    ) -> list[ExportResult]:
        """Полный цикл: сборка артефактов и идемпотентное сохранение."""
        return self.persist_artifacts(session, job, self.build_artifacts(job, cards, mapping, context))

    def download_url(self, artifact: ExportArtifact) -> str:
        """Временная ссылка на скачивание сохранённого артефакта."""
        if self._storage is None:
            raise AppError(
                code="EXPORT_STORAGE_NOT_CONFIGURED",
                message="Хранилище артефактов экспорта не настроено.",
                category=ErrorCategory.INFRASTRUCTURE,
                http_status=500,
                retryable=False,
            )
        return self._storage.download_url(key=artifact.storage_key)
