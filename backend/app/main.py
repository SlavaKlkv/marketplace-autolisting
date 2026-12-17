"""Точка входа HTTP API FastAPI платформы Marketplace AutoListing."""

from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
import time
from uuid import uuid4

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware

from app.api.health import router as health_router
from app.api.v1.cards.router import OPENAPI_TAGS as CARDS_OPENAPI_TAGS
from app.api.v1.router import api_v1_router
from app.config import get_settings
from app.errors import register_exception_handlers
from app.logging_config import bind_log_context, clear_log_context, configure_logging, get_logger
from app.services.advisory_locks import close_lock_engines
from app.services.api_resilience import ApiResilienceMiddleware, close_api_resilience
from app.services.http_client import close_http_clients

logger = get_logger(__name__)

_OPENAPI_TAGS: list[dict[str, str]] = [
    {"name": "health", "description": "Проверка доступности сервиса"},
    {"name": "meta", "description": "Метаданные платформы и лимиты"},
    {"name": "jobs", "description": "Задачи обработки загрузок"},
    {"name": "uploads", "description": "Загрузка исходных файлов"},
    *CARDS_OPENAPI_TAGS,
    {"name": "exports", "description": "Экспорт карточек"},
    {"name": "admin", "description": "Административные операции"},
    {"name": "marketplace", "description": "Публикация на маркетплейсы"},
]


@asynccontextmanager
async def _lifespan(_application: FastAPI) -> AsyncIterator[None]:
    """Управляет жизненным циклом приложения и закрывает общие HTTP-клиенты и пул блокировок."""
    try:
        yield
    finally:
        close_http_clients()
        close_lock_engines()
        await close_api_resilience()


def create_app() -> FastAPI:
    """Создаёт и конфигурирует экземпляр приложения FastAPI."""
    settings = get_settings()
    configure_logging(
        level=settings.log_level,
        log_format=settings.log_format,
        environment=settings.environment,
    )

    application = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        openapi_url=f"{settings.api_v1_prefix}/openapi.json",
        docs_url=f"{settings.api_v1_prefix}/docs",
        openapi_tags=_OPENAPI_TAGS,
        lifespan=_lifespan,
    )

    # Защита от перегрузки ставится ПЕРЕД CORS и логированием: отклонённые запросы
    # (413/429/503) не выполняют работу обработчиков и не пишут лишние логи запросов.
    # `add_middleware` в Starlette оборачивает: последний добавленный становится внешним.
    application.add_middleware(ApiResilienceMiddleware, settings=settings)

    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @application.middleware("http")
    async def request_logging_middleware(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        raw_request_id = request.headers.get("X-Request-ID")
        request_id = raw_request_id.strip() if raw_request_id and raw_request_id.strip() else str(uuid4())
        request.state.request_id = request_id

        clear_log_context()
        bind_log_context(request_id=request_id, method=request.method, path=request.url.path)
        started_at = time.perf_counter()
        try:
            response = await call_next(request)
            duration_ms = round((time.perf_counter() - started_at) * 1000, 2)
            response.headers["X-Request-ID"] = request_id
            log_method = logger.debug if request.url.path == "/health" else logger.info
            log_method("http_request_completed", status_code=response.status_code, duration_ms=duration_ms)
            return response
        finally:
            clear_log_context()

    register_exception_handlers(application)
    application.include_router(health_router)
    application.include_router(api_v1_router, prefix=settings.api_v1_prefix)
    return application


app = create_app()
