"""Доменные перечисления статусов и справочников (разделы 10 и 12 ТЗ)."""

from enum import StrEnum


class SupportedLocale(StrEnum):
    """Поддерживаемые локали интерфейса и товарных карточек MVP."""

    RU = "ru"
    EN = "en"
    ZH_CN = "zh-CN"


class SupportedSourceFormat(StrEnum):
    """Разрешённые форматы входных материалов MVP."""

    PDF = "PDF"
    DOCX = "DOCX"
    PPTX = "PPTX"
    JPEG = "JPEG"
    PNG = "PNG"
    TIFF = "TIFF"
    WEBP = "WEBP"
    TXT = "TXT"
    CSV = "CSV"
    XLSX = "XLSX"


class ProcessingOutcome(StrEnum):
    """Итог технической обработки задачи (не путать с согласованием)."""

    IN_PROGRESS = "IN_PROGRESS"
    COMPLETED = "COMPLETED"
    COMPLETED_WITH_ERRORS = "COMPLETED_WITH_ERRORS"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


class WorkflowStatus(StrEnum):
    """Сводный workflow-статус задачи для UI/уведомлений."""

    DRAFT = "DRAFT"
    AWAITING_UPLOAD = "AWAITING_UPLOAD"
    SCANNING = "SCANNING"
    PROCESSING = "PROCESSING"
    RETRYING_FILES = "RETRYING_FILES"
    MATCHING = "MATCHING"
    GENERATING_CARDS = "GENERATING_CARDS"
    AWAITING_CLARIFICATION = "AWAITING_CLARIFICATION"
    AWAITING_AI_DECISION = "AWAITING_AI_DECISION"
    READY_FOR_REVIEW = "READY_FOR_REVIEW"
    PARTIALLY_APPROVED = "PARTIALLY_APPROVED"
    APPROVED = "APPROVED"
    EXPORTING = "EXPORTING"
    DONE = "DONE"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


class ApprovalStatus(StrEnum):
    """Статус пользовательского согласования конкретной версии карточки."""

    PENDING = "PENDING"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"


class PublicationStatus(StrEnum):
    """Статус публикации карточки на маркетплейсе (независимо от approval)."""

    NOT_SUBMITTED = "NOT_SUBMITTED"
    VALIDATING = "VALIDATING"
    SUBMITTED = "SUBMITTED"
    PUBLISHED = "PUBLISHED"
    FAILED = "FAILED"
    UNCONFIRMED = "UNCONFIRMED"


class ModerationStatus(StrEnum):
    """Статус внешней модерации/compliance площадки (если применимо)."""

    NOT_CHECKED = "NOT_CHECKED"
    NOT_APPLICABLE = "NOT_APPLICABLE"
    PENDING = "PENDING"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"


class ScanStatus(StrEnum):
    """Статус антивирусной проверки объекта в S3 quarantine."""

    PENDING = "PENDING"
    CLEAN = "CLEAN"
    INFECTED = "INFECTED"
    SCAN_LIMIT_EXCEEDED = "SCAN_LIMIT_EXCEEDED"
    SCAN_ERROR = "SCAN_ERROR"


class SourceCatalogDirection(StrEnum):
    """Начальные значения справочника направления исходного каталога."""

    BATHROOM_FIXTURES = "BATHROOM_FIXTURES"
    FURNITURE = "FURNITURE"
    HARDWARE_BUILDING_MATERIALS = "HARDWARE_BUILDING_MATERIALS"


class SourceCatalogSubgroup(StrEnum):
    """Начальные значения справочника подгруппы исходного каталога."""

    OFFICE_FURNITURE = "OFFICE_FURNITURE"


class AssortmentPriceSegment(StrEnum):
    """Начальные значения ценового сегмента ассортимента."""

    MID_RANGE = "MID_RANGE"
    MID_TO_HIGH_END = "MID_TO_HIGH_END"


class ProductEntityRole(StrEnum):
    """Роль товарной сущности во внутренней схеме."""

    MODEL = "MODEL"
    STANDALONE_SELLABLE = "STANDALONE_SELLABLE"
    BUNDLE = "BUNDLE"


class ComponentRelationType(StrEnum):
    """Тип связи комплекта/модели с компонентом."""

    REQUIRED_PART = "REQUIRED_PART"
    OPTIONAL_ACCESSORY = "OPTIONAL_ACCESSORY"
    SPARE_PART = "SPARE_PART"
    CONSUMABLE = "CONSUMABLE"
    INCLUDED_COMPONENT = "INCLUDED_COMPONENT"


class MatchCandidateStatus(StrEnum):
    """Статус кандидата дедупликации товаров."""

    OPEN = "OPEN"
    CONFIRMED_SAME = "CONFIRMED_SAME"
    CONFIRMED_DISTINCT = "CONFIRMED_DISTINCT"
    DEFERRED = "DEFERRED"


class MatchEntityType(StrEnum):
    """Тип сущности в кандидате дедупликации."""

    PRODUCT = "PRODUCT"
    VARIANT = "VARIANT"


class BlockRelationType(StrEnum):
    """Тип связи между блоками исходных документов."""

    CAPTION_OF = "CAPTION_OF"
    CONTINUES = "CONTINUES"
    REFERENCES = "REFERENCES"
    BELONGS_TO = "BELONGS_TO"


class EnrichmentMode(StrEnum):
    """Режим обогащения: OFF — только источник, SAFE_ENRICHMENT — кандидаты из внешних источников."""

    OFF = "OFF"
    SAFE_ENRICHMENT = "SAFE_ENRICHMENT"


class FactConfirmationSource(StrEnum):
    """Кто подтвердил значение факта (нужно для допуска записи в факты)."""

    NONE = "NONE"
    USER_CONFIRMED = "USER_CONFIRMED"
    SOURCE_DOCUMENT_RULE = "SOURCE_DOCUMENT_RULE"


class ClarificationStatus(StrEnum):
    """Статус уточняющего вопроса пользователю."""

    OPEN = "OPEN"
    ANSWERED = "ANSWERED"
    RESOLVED = "RESOLVED"


class OutboxStatus(StrEnum):
    """Статус записи Transactional Outbox."""

    PENDING = "PENDING"
    LEASED = "LEASED"
    PUBLISHED = "PUBLISHED"
    FAILED = "FAILED"
    DEAD = "DEAD"


class StageRunStatus(StrEnum):
    """Статус попытки этапа обработки."""

    PENDING = "PENDING"
    RUNNING = "RUNNING"
    PAUSED = "PAUSED"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    SKIPPED = "SKIPPED"
    CANCELLED = "CANCELLED"


class AssociationStatus(StrEnum):
    """Статус привязки evidence к сущности."""

    UNLINKED = "UNLINKED"
    CANDIDATE = "CANDIDATE"
    CONFIRMED = "CONFIRMED"
    REJECTED = "REJECTED"


class EvidenceSourceType(StrEnum):
    """Тип происхождения доказательства поля."""

    SOURCE_DOCUMENT = "SOURCE_DOCUMENT"
    EXTERNAL_WEB = "EXTERNAL_WEB"
    AI_GENERATED = "AI_GENERATED"
    USER_INPUT = "USER_INPUT"


class ExtractionRoute(StrEnum):
    """Маршрут извлечения значения по правилам 5.2.6."""

    DETERMINISTIC = "DETERMINISTIC"
    OCR_LAYOUT = "OCR_LAYOUT"
    LLM = "LLM"
    LLM_ESCALATED = "LLM_ESCALATED"


class OcrEngine(StrEnum):
    """Фактический движок, давший текст страницы."""

    NATIVE = "native"
    PADDLE = "paddle"
    DOCLING = "docling"


class OcrEngineMode(StrEnum):
    """Режим выбора OCR в CatalogProfile / settings."""

    AUTO = "auto"
    PADDLE = "paddle"
    DOCLING = "docling"


class PageProcessingStatus(StrEnum):
    """Агрегированный статус обработки страницы."""

    PENDING = "PENDING"
    IN_PROGRESS = "IN_PROGRESS"
    COMPLETED = "COMPLETED"
    COMPLETED_WITH_ERRORS = "COMPLETED_WITH_ERRORS"
    FAILED = "FAILED"


class BenchmarkSplit(StrEnum):
    """Фиксированные выборки MPA Benchmark без дублирования наборов."""

    DEV = "DEV"
    HOLDOUT = "HOLDOUT"
    CHALLENGE = "CHALLENGE"
    PUBLIC = "PUBLIC"
