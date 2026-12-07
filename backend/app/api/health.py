"""Внутренний endpoint `GET /health` для проверки состояния инфраструктуры и провайдеров."""

import socket

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy import text

from app.config import Settings, get_settings
from app.database import create_sync_engine_and_session
from app.schemas.common import ComponentHealth, HealthResponse

router = APIRouter(tags=["health"])


class HealthCheckService:
    """Сервис безопасной проверки доступности инфраструктурных компонентов."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def check(self) -> HealthResponse:
        """Возвращает агрегированный статус компонентов без утечки секретов и внутренних URL."""
        components: dict[str, ComponentHealth] = {
            "postgres": self._check_postgres(),
            "redis": self._check_redis(),
            "rabbitmq": self._check_rabbitmq(),
            "s3": self._check_s3(),
            "clamav": self._check_clamav(),
            "model_providers": self._check_model_providers(),
        }
        overall_ok = all(item.status in {"ok", "disabled"} for item in components.values())
        return HealthResponse(
            status="ok" if overall_ok else "degraded",
            environment=self._settings.environment,
            components=components,
        )

    def _check_postgres(self) -> ComponentHealth:
        """Проверяет соединение с PostgreSQL через короткий запрос `SELECT 1`."""
        engine = None
        try:
            engine, _ = create_sync_engine_and_session(self._settings.sync_database_url)
            with engine.connect() as conn:
                conn.execute(text("SELECT 1"))
            return ComponentHealth(status="ok", detail="connected")
        except Exception:
            return ComponentHealth(status="degraded", detail="unavailable")
        finally:
            if engine is not None:
                engine.dispose()

    def _check_redis(self) -> ComponentHealth:
        """Проверяет PING Redis без раскрытия URL."""
        try:
            from redis import Redis

            client = Redis.from_url(self._settings.redis_url, socket_connect_timeout=1.5)
            try:
                if client.ping():
                    return ComponentHealth(status="ok", detail="reachable")
            finally:
                client.close()
        except Exception:
            return ComponentHealth(status="degraded", detail="unavailable")
        return ComponentHealth(status="degraded", detail="unavailable")

    def _check_rabbitmq(self) -> ComponentHealth:
        """Проверяет TCP-доступность брокера без credentials в ответе."""
        from app.workers.outbox_dispatcher import rabbitmq_is_reachable

        if rabbitmq_is_reachable(self._settings.rabbitmq_url):
            return ComponentHealth(status="ok", detail="reachable")
        return ComponentHealth(status="degraded", detail="unavailable")

    def _check_s3(self) -> ComponentHealth:
        """Проверяет head_bucket quarantine без утечки endpoint/ключей."""
        try:
            from app.services.s3 import S3StorageService

            S3StorageService(self._settings).ensure_buckets()
            return ComponentHealth(status="ok", detail="reachable")
        except Exception:
            return ComponentHealth(status="degraded", detail="unavailable")

    def _check_clamav(self) -> ComponentHealth:
        """Проверяет TCP-доступность `clamd`, не запуская тяжёлое сканирование."""
        if not self._settings.clamav_enabled:
            return ComponentHealth(status="disabled", detail="disabled")
        try:
            with socket.create_connection(
                (self._settings.clamav_host, self._settings.clamav_port),
                timeout=1.5,
            ):
                return ComponentHealth(status="ok", detail="reachable")
        except OSError:
            return ComponentHealth(status="degraded", detail="unavailable")

    def _check_model_providers(self) -> ComponentHealth:
        """Оценивает конфигурацию LLM-провайдеров без выполнения платного вызова."""
        cloud = bool(self._settings.openrouter_api_key.strip())
        local = self._settings.local_vision_enabled and bool(
            self._settings.local_vision_base_url.strip()
        )
        configured = cloud or local
        if configured:
            return ComponentHealth(status="ok", detail="configured")
        return ComponentHealth(status="disabled", detail="not_configured")


def get_health_service(settings: Settings = Depends(get_settings)) -> HealthCheckService:
    """DI-провайдер сервиса health-проверки."""
    return HealthCheckService(settings)


@router.get("/health", response_model=HealthResponse, summary="Проверка состояния сервиса")
async def health_check(
    response: Response,
    service: HealthCheckService = Depends(get_health_service),
) -> HealthResponse:
    """Возвращает статус сервиса (`200` при готовности или `503` при деградации)."""
    result = service.check()
    if result.status != "ok":
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return result
