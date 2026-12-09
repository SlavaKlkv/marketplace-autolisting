"""Зависимости FastAPI Этапа 5: профиль контента, агент карточек, провайдер курсов и доступ админа."""

from __future__ import annotations

import hmac
import logging
from pathlib import Path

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
from app.services.content_profile import ContentProfileContract, resolve_content_profile

audit_logger = logging.getLogger("app.audit")


def _profile_dirs(settings: Settings) -> list[Path]:
    return [
        Path(settings.content_profiles_dir),
        Path(__file__).resolve().parents[4] / "configs" / "content_profiles",
    ]


def get_content_profile(settings: Settings = Depends(get_settings)) -> ContentProfileContract:
    """Активный профиль контента: смонтированный каталог → каталог репозитория → встроенный."""
    for directory in _profile_dirs(settings):
        if directory.is_dir():
            return resolve_content_profile(directory, settings.content_profile_code)
    return resolve_content_profile(Path("/nonexistent"), settings.content_profile_code)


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
