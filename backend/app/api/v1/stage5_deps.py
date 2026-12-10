"""Зависимости FastAPI Этапа 5: профиль контента, агент карточек, провайдер курсов и доступ админа."""

from __future__ import annotations

import hmac
import logging

from fastapi import Depends, Header

from app.agents.card_content import CardContentAgent, ProviderCardGenerator
from app.config import Settings, get_settings
from app.errors import AppError, ErrorCategory
from app.providers.fx import (
    HttpExchangeRateProvider,
    StaticExchangeRateProvider,
    StaticOrHttpExchangeRateProvider,
    parse_static_rates,
)
from app.providers.openrouter import OpenRouterChatProvider
from app.services.clamav import ClamAVScanner
from app.services.content_profile import ContentProfileContract, resolve_content_profile_for_settings
from app.services.s3 import S3StorageService

audit_logger = logging.getLogger("app.audit")


def get_content_profile(settings: Settings = Depends(get_settings)) -> ContentProfileContract:
    """Активный профиль контента: смонтированный каталог → каталог репозитория → встроенный."""
    return resolve_content_profile_for_settings(settings)


def get_card_agent(
    profile: ContentProfileContract = Depends(get_content_profile),
    settings: Settings = Depends(get_settings),
) -> CardContentAgent:
    """Card Content Agent: OpenRouter при наличии ключа, иначе детерминированный генератор."""
    api_key = settings.openrouter_api_key.strip()
    model = settings.openrouter_text_model.strip()
    if api_key and model:
        provider = OpenRouterChatProvider(
            api_key=api_key,
            model=model,
            url=settings.openrouter_chat_completions_url,
        )
        return CardContentAgent(profile=profile, generator=ProviderCardGenerator(provider))
    return CardContentAgent(profile=profile)


def get_exchange_rate_provider(settings: Settings = Depends(get_settings)) -> StaticOrHttpExchangeRateProvider:
    """HTTP-провайдер курсов (если задан URL) с откатом на статические курсы из настроек."""
    static = StaticExchangeRateProvider(parse_static_rates(settings.fx_static_rates))
    http = HttpExchangeRateProvider(settings.fx_provider_url) if settings.fx_provider_url else None
    return StaticOrHttpExchangeRateProvider(static, http)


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
    """Доступ админ-панели: токен `X-Admin-Token`; без настроенного токена открыт только вне prod."""
    if not settings.admin_api_token:
        if settings.environment == "prod":
            raise AppError(
                code="ADMIN_DISABLED",
                message="Админ-панель отключена: не задан ADMIN_API_TOKEN.",
                category=ErrorCategory.AUTH_CONFIG,
                http_status=403,
                retryable=False,
            )
        return x_admin_actor or "dev-admin"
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
