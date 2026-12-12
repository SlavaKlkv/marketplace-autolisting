"""Общие Pydantic-схемы ответов сервиса (health, метаданные и ошибки)."""

from typing import Literal

from pydantic import BaseModel, Field


class ComponentHealth(BaseModel):
    """Безопасное состояние отдельного инфраструктурного компонента."""

    status: Literal["ok", "degraded", "disabled"]
    detail: str


class HealthResponse(BaseModel):
    """Ответ внутреннего endpoint `GET /health` без раскрытия секретов и внутренних адресов."""

    status: Literal["ok", "degraded"]
    environment: Literal["dev", "test", "prod"]
    components: dict[str, ComponentHealth]


class SystemLimitsResponse(BaseModel):
    """Активные лимиты загрузки и обработки, применяемые в текущем окружении."""

    max_file_size_mib: int
    max_task_size_gib: int
    max_files_per_task: int
    max_pdf_pages: int
    multipart_threshold_mib: int


class CurrencyMeta(BaseModel):
    """Элемент справочника валют для UI (только enabled)."""

    code: str
    minor_units: int = 2


class MetaResponse(BaseModel):
    """Справочная метаинформация `/api/v1/meta` для Mini App и админ-панели."""

    app_name: str
    environment: Literal["dev", "test", "prod"]
    api_version: str = "v1"
    default_ui_locale: Literal["ru", "en", "zh-CN"]
    supported_locales: list[str] = Field(default_factory=lambda: ["ru", "en", "zh-CN"])
    supported_formats: list[str]
    limits: SystemLimitsResponse
    currencies: list[CurrencyMeta] = Field(default_factory=list)
    locale_currencies: dict[str, str] = Field(default_factory=dict)
    external_search_enabled: bool
    ai_attribute_generation_enabled: bool
    ai_access_required: bool = False
    ai_access_authorized: bool = True
