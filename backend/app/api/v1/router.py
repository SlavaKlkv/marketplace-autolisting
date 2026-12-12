"""Сводный роутер `/api/v1` и базовый endpoint метаданных."""

from fastapi import APIRouter, Depends, Header

from app.api.v1 import admin, cards, exports, jobs, marketplace, uploads
from app.api.v1.stage5_deps import is_ai_access_required, is_ai_authorized
from app.config import Settings, get_settings
from app.schemas.common import CurrencyMeta, MetaResponse, SystemLimitsResponse
from app.schemas.enums import SupportedLocale, SupportedSourceFormat
from app.services.currency_catalog import resolve_currency_catalog_for_settings

api_v1_router = APIRouter()


@api_v1_router.get("/meta", response_model=MetaResponse, tags=["meta"], summary="Метаданные платформы и лимиты")
async def get_meta(
    settings: Settings = Depends(get_settings),
    x_ai_token: str | None = Header(default=None),
) -> MetaResponse:
    """Возвращает активные лимиты, поддерживаемые форматы, локали, валюты и статус AI-доступа."""
    catalog = resolve_currency_catalog_for_settings(settings)
    return MetaResponse(
        app_name=settings.app_name,
        environment=settings.environment,
        default_ui_locale=settings.default_ui_locale,
        supported_locales=[locale.value for locale in SupportedLocale],
        supported_formats=[fmt.value for fmt in SupportedSourceFormat],
        limits=SystemLimitsResponse(
            max_file_size_mib=settings.max_file_size_mib,
            max_task_size_gib=settings.max_task_size_gib,
            max_files_per_task=settings.max_files_per_task,
            max_pdf_pages=settings.max_pdf_pages,
            multipart_threshold_mib=settings.multipart_threshold_mib,
        ),
        currencies=[
            CurrencyMeta(code=entry.code, minor_units=entry.minor_units)
            for entry in catalog.currencies
            if entry.enabled
        ],
        locale_currencies=dict(catalog.locale_defaults),
        external_search_enabled=settings.external_search_enabled,
        ai_attribute_generation_enabled=settings.ai_attribute_generation_enabled,
        ai_access_required=is_ai_access_required(settings),
        ai_access_authorized=is_ai_authorized(settings, x_ai_token),
    )


api_v1_router.include_router(jobs.router)
api_v1_router.include_router(uploads.router)
api_v1_router.include_router(cards.router)
api_v1_router.include_router(exports.router)
api_v1_router.include_router(admin.router)
api_v1_router.include_router(marketplace.router)
