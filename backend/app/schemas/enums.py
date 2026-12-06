"""Базовые перечисления доменной модели и API (разделы 10 и 12 ТЗ)."""

from enum import StrEnum


class SupportedLocale(StrEnum):
    """Поддерживаемые локали интерфейса и товарных карточек MVP."""

    RU = "ru"
    EN = "en"
    ZH_CN = "zh-CN"


class SupportedSourceFormat(StrEnum):
    """Разрешённые форматы входных материалов MVP (раздел 17 ТЗ)."""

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
    """Итог технической обработки задачи."""

    IN_PROGRESS = "IN_PROGRESS"
    COMPLETED = "COMPLETED"
    COMPLETED_WITH_ERRORS = "COMPLETED_WITH_ERRORS"
    FAILED = "FAILED"


class ApprovalStatus(StrEnum):
    """Статус пользовательского согласования конкретной версии карточки."""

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
