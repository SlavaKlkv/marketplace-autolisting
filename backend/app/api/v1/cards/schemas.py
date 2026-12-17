"""Pydantic-модели запросов и ответов API карточек."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field

from app.services.readiness import ReadinessReport


class LocaleOut(BaseModel):
    """Локализация карточки с дословным оригиналом и меткой «Оригинал»."""

    locale: str
    title: str | None
    description: str | None
    original_title: str | None
    original_description: str | None
    original_language: str | None
    is_original: bool
    origin_label: str
    fields: dict[str, Any]


class CardSummary(BaseModel):
    """Краткое представление актуальной версии карточки."""

    card_id: UUID
    version: int
    fingerprint: str
    approval_status: str
    processing_job_id: UUID
    category_code: str | None
    category_path: str | None
    title: str | None
    price: dict[str, Any] | None


class FieldReviewItemOut(BaseModel):
    """Кандидат обогащения / элемент проверки поля."""

    id: UUID
    target_field: str
    status: str
    reason: str | None
    candidate_value: str | None
    evidence_id: UUID | None
    source_type: str | None
    publisher_domain: str | None
    canonical_url: str | None


class MediaOut(BaseModel):
    """Медиафайл карточки с признаками основного/исключённого."""

    id: UUID
    storage_key: str
    mime_type: str | None
    width: int | None
    height: int | None
    is_exact_duplicate: bool
    is_primary: bool
    is_excluded: bool
    content_url: str | None = None


class DeleteMediaResponse(BaseModel):
    """Результат удаления фотографии карточки."""

    deleted: bool = True
    card: CardSummary


class ClarificationOut(BaseModel):
    """Уточнение пользователю."""

    id: UUID
    question_id: str
    question_version: int
    scope_type: str
    target_field: str | None
    reason: str | None
    question_text: str
    question_params: dict[str, Any] = Field(default_factory=dict)
    is_blocking: bool
    answer_options: list[Any]
    answer_text: str | None
    status: str


class CardSourceLocationOut(BaseModel):
    """Место в исходном документе (страница, лист, локатор)."""

    locator: str
    page_number: int | None = None
    sheet_name: str | None = None
    preview_url: str | None = None


class CardSourceOut(BaseModel):
    """Исходный файл, из которого сформирована карточка."""

    document_id: UUID
    filename: str
    source_format: str | None = None
    mime_type: str | None = None
    extraction_routes: list[str] = Field(default_factory=list)
    total_pages: int = 0
    locations: list[CardSourceLocationOut] = Field(default_factory=list)
    preview_url: str | None = None
    file_url: str | None = None
    can_preview: bool = False


class CardDetail(CardSummary):
    """Полная карточка для Side-by-side Review."""

    payload: dict[str, Any]
    field_origins: dict[str, str]
    locales: list[LocaleOut]
    review_items: list[FieldReviewItemOut]
    media: list[MediaOut]
    sources: list[CardSourceOut] = Field(default_factory=list)
    clarifications: list[ClarificationOut]
    readiness: ReadinessReport
    approval_current: bool


class CardVersionOut(BaseModel):
    """Запись истории версий."""

    from_version: int | None
    to_version: int
    change_source: str
    from_fingerprint: str | None
    to_fingerprint: str
    created_at: datetime


class RestoreVersionRequest(BaseModel):
    """Восстановление всей версии или выбранных полей из истории карточки."""

    expected_version: int | None = Field(default=None, ge=1)
    expected_fingerprint: str | None = None
    fields: list[str] | None = None
    locale: Literal["ru", "en", "zh-CN"] | None = None
    actor: str | None = None


class EditResponse(BaseModel):
    """Результат изменения: актуальная карточка и признак новой версии."""

    created_new_version: bool
    card: CardSummary


class VersionGuard(BaseModel):
    """Ссылка на версию, на основе которой принято решение (защита от устаревших данных)."""

    version: int = Field(ge=1)
    fingerprint: str = Field(min_length=8)


class LocaleTextEdit(BaseModel):
    """Правка заголовка и описания одной локали внутри PATCH карточки."""

    title: str | None = None
    description: str | None = None


class EditCardRequest(BaseModel):
    """Правка карточки: любая правка порождает новую PENDING-версию."""

    expected_version: int | None = Field(default=None, ge=1)
    expected_fingerprint: str | None = None
    fields: dict[str, Any] = Field(default_factory=dict)
    locale_edits: dict[Literal["ru", "en", "zh-CN"], LocaleTextEdit] | None = None
    price: dict[str, Any] | None = None
    clear_price: bool = False
    category: dict[str, Any] | None = None
    media: dict[str, Any] | None = None
    actor: str | None = None


class EditLocaleRequest(BaseModel):
    """Правка локализованного текста карточки."""

    expected_version: int | None = Field(default=None, ge=1)
    expected_fingerprint: str | None = None
    title: str | None = None
    description: str | None = None
    actor: str | None = None


class ReviewRequest(VersionGuard):
    """Решение по конкретной версии карточки."""

    decision: Literal["APPROVED", "REJECTED"]
    reviewer: str | None = None
    comment: str | None = None
    locale: Literal["ru", "en", "zh-CN"] | None = None


class BulkReviewItem(VersionGuard):
    """Элемент массового решения."""

    card_id: UUID


class BulkReviewRequest(BaseModel):
    """Массовое согласование: каждая карточка проверяется по своей версии и fingerprint."""

    decision: Literal["APPROVED", "REJECTED"]
    items: list[BulkReviewItem] = Field(min_length=1, max_length=200)
    reviewer: str | None = None
    locale: Literal["ru", "en", "zh-CN"] | None = None


class BulkReviewResult(BaseModel):
    """Результат по одной карточке массовой операции."""

    card_id: UUID
    ok: bool
    error_code: str | None = None
    version: int | None = None


class RegenerateRequest(BaseModel):
    """Адресная перегенерация выбранных полей."""

    expected_version: int | None = Field(default=None, ge=1)
    expected_fingerprint: str | None = None
    fields: list[str] = Field(min_length=1)
    locale: Literal["ru", "en", "zh-CN"] = "ru"
    actor: str | None = None


class FieldDecisionRequest(VersionGuard):
    """Решение по кандидату обогащения."""

    decision: Literal["ACCEPT", "REJECT"]
    decided_by: str | None = None
    comment: str | None = None


class AcceptSuitableRequest(VersionGuard):
    """«Принять все подходящие» кандидаты обогащения."""

    decided_by: str | None = None


class AcceptSuitableResponse(BaseModel):
    """Результат массового принятия кандидатов."""

    accepted_item_ids: list[UUID]
    created_new_version: bool
    card: CardSummary


class AnswerRequest(BaseModel):
    """Ответ на уточнение."""

    answer_text: str = Field(min_length=1)
    question_version: int | None = Field(default=None, ge=1)


class UserRequestBody(BaseModel):
    """Свободный текстовый запрос пользователя по карточке."""

    text: str = Field(min_length=1, max_length=2000)
    target_field: str | None = None


class FxRefreshResponse(BaseModel):
    """Результат применения снимка курса к карточкам задачи."""

    snapshot_fingerprint: str
    rates: dict[str, str]
    new_versions: int
    unchanged: int


class FxRatesResponse(BaseModel):
    """Актуальные курсы валют относительно базовой валюты."""

    base: str
    source: str
    rates: dict[str, str]
