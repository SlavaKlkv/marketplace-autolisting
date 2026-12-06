"""Точка входа HTTP API FastAPI платформы Marketplace AutoListing."""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.health import router as health_router
from app.api.v1.router import api_v1_router
from app.config import get_settings
from app.errors import register_exception_handlers


def create_app() -> FastAPI:
    """Создаёт и конфигурирует экземпляр приложения FastAPI."""
    settings = get_settings()
    application = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        openapi_url=f"{settings.api_v1_prefix}/openapi.json",
        docs_url=f"{settings.api_v1_prefix}/docs",
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    register_exception_handlers(application)
    application.include_router(health_router)
    application.include_router(api_v1_router, prefix=settings.api_v1_prefix)
    return application


app = create_app()
