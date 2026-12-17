"""Зависимости FastAPI Этапа 5: профиль контента, агент карточек, провайдер курсов и доступ админа."""

from __future__ import annotations

import hmac
import logging

from fastapi import Depends, Header
from sqlalchemy.orm import Session

from app.agents.card_content import CardContentAgent
from app.config import Settings, get_settings
from app.deps import get_sync_session
from app.errors import AppError, ErrorCategory
from app.providers.fx import (
    DatabaseExchangeRateProvider,
    HttpExchangeRateProvider,
    StaticExchangeRateProvider,
    StaticOrHttpExchangeRateProvider,
    parse_static_rates,
)
from app.services.clamav import ClamAVScanner
from app.services.content_profile import ContentProfileContract, resolve_content_profile_for_settings
from app.services.job_pipeline.cards import build_card_agent, build_text_provider
from app.services.localization import ProviderTextTranslator, TextTranslator, system_messages
from app.services.s3 import S3StorageService

audit_logger = logging.getLogger("app.audit")


def get_content_profile(settings: Settings = Depends(get_settings)) -> ContentProfileContract:
    """Активный профиль контента: смонтированный каталог → каталог репозитория → встроенный."""
    return resolve_content_profile_for_settings(settings)


def get_request_locale(
    settings: Settings = Depends(get_settings),
    accept_language: str | None = Header(default=None, alias="Accept-Language"),
) -> str:
    """Локаль запроса для локализации системных сообщений (из `Accept-Language` или дефолт настроек)."""
    if accept_language:
        return system_messages.locale_from_accept_language(accept_language)
    return system_messages.normalize_locale(settings.default_ui_locale)


def is_ai_access_required(settings: Settings) -> bool:
    """Требуется ли токен `X-AI-Token` для вызова облачных LLM/VLM."""
    return bool(settings.ai_access_token.strip()) or settings.environment == "prod"


def is_ai_authorized(settings: Settings, x_ai_token: str | None) -> bool:
    """Проверяет право на вызов облачных LLM/VLM по заголовку `X-AI-Token`."""
    expected = settings.ai_access_token.strip()
    if not expected:
        return settings.environment != "prod"
    if not x_ai_token:
        return False
    return hmac.compare_digest(x_ai_token, expected)


def get_card_agent(
    profile: ContentProfileContract = Depends(get_content_profile),
    settings: Settings = Depends(get_settings),
    x_ai_token: str | None = Header(default=None),
) -> CardContentAgent:
    """Card Content Agent: heavy-слой при валидном `X-AI-Token`, иначе базовый deterministic-режим."""
    if not is_ai_authorized(settings, x_ai_token):
        return build_card_agent(settings, profile, deterministic=True)
    return build_card_agent(settings, profile, tier="heavy")


def get_text_translator(
    settings: Settings = Depends(get_settings),
    x_ai_token: str | None = Header(default=None),
) -> TextTranslator | None:
    """Переводчик текстов для локализации динамических подписей; None без доступа к AI-модели."""
    if not is_ai_authorized(settings, x_ai_token):
        return None
    provider = build_text_provider(settings, tier="standard")
    return ProviderTextTranslator(provider) if provider is not None else None


def get_exchange_rate_provider(
    settings: Settings = Depends(get_settings),
    session: Session = Depends(get_sync_session),
) -> StaticOrHttpExchangeRateProvider:
    """Цепочка курсов: HTTP-провайдеры по приоритету → последний курс из БД → статический фолбэк."""
    static = StaticExchangeRateProvider(parse_static_rates(settings.fx_static_rates))
    urls = [item.strip() for item in settings.fx_provider_url.split(",") if item.strip()]
    http_providers = [HttpExchangeRateProvider(url) for url in urls]
    db_provider = DatabaseExchangeRateProvider(session) if settings.environment != "test" else None
    return StaticOrHttpExchangeRateProvider(static, http_providers or None, db=db_provider)


def get_media_storage(settings: Settings = Depends(get_settings)) -> S3StorageService:
    """Хранилище S3 для загрузки и выдачи медиафайлов карточки."""
    return S3StorageService(settings)


def get_media_scanner(settings: Settings = Depends(get_settings)) -> ClamAVScanner:
    """Антивирусный сканер ClamAV для загружаемых фотографий карточки."""
    return ClamAVScanner(settings)


def require_admin(
    settings: Settings = Depends(get_settings),
    x_admin_token: str | None = Header(default=None),
    x_admin_actor: str | None = Header(default=None),
) -> str:
    """Доступ админ-панели: при заданном `ADMIN_API_TOKEN` нужен заголовок `X-Admin-Token`; иначе открыт всем."""
    if not settings.admin_api_token:
        return x_admin_actor or "open-admin"
    if not x_admin_token or not hmac.compare_digest(x_admin_token, settings.admin_api_token):
        raise AppError(
            code="ADMIN_FORBIDDEN",
            message="Недостаточно прав для административной панели.",
            category=ErrorCategory.AUTH_CONFIG,
            http_status=403,
            retryable=False,
        )
    return x_admin_actor or "admin"


def audit(actor: str, action: str, **details: object) -> None:
    """Журнал аудита административных действий (структурированная запись в логгер `app.audit`)."""
    audit_logger.info("admin_action", extra={"actor": actor, "action": action, "details": details})
