"""Конфигурация приложения Marketplace AutoListing из переменных окружения."""

from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Параметры запуска API, воркеров, хранилищ и лимитов обработки."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = "Marketplace AutoListing"
    environment: Literal["dev", "test", "prod"] = "dev"
    api_v1_prefix: str = "/api/v1"
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    # Раздельные строки подключения: asyncpg для FastAPI, psycopg для Celery и Alembic
    database_url: str = "postgresql+asyncpg://postgres:postgres@postgres:5432/autolisting_dev"
    sync_database_url: str = "postgresql+psycopg://postgres:postgres@postgres:5432/autolisting_dev"

    redis_url: str = "redis://redis:6379/0"
    rabbitmq_url: str = "amqp://guest:guest@rabbitmq:5672//"

    # Объектное хранилище (S3-совместимый интерфейс; по умолчанию MinIO в локальном Compose)
    s3_endpoint_url: str = "http://s3:9000"
    s3_public_endpoint_url: str = "http://127.0.0.1:9000"
    s3_region: str = "eu-central-1"
    s3_access_key: str = "minioadmin"
    s3_secret_key: str = "minioadmin"
    s3_quarantine_bucket: str = "autolisting-quarantine"
    s3_storage_bucket: str = "autolisting-storage"
    s3_presigned_ttl_seconds: int = Field(default=900, ge=60, le=3600)
    multipart_threshold_mib: int = Field(default=100, ge=5)

    # Антивирусная проверка ClamAV до допуска файла в pipeline
    clamav_host: str = "clamav"
    clamav_port: int = Field(default=3310, ge=1, le=65535)
    clamav_timeout_seconds: int = Field(default=30, ge=5)
    clamav_enabled: bool = True

    # Начальные конфигурируемые лимиты загрузки MVP (раздел 12 ТЗ)
    max_file_size_mib: int = Field(default=256, ge=1)
    max_task_size_gib: int = Field(default=1, ge=1)
    max_files_per_task: int = Field(default=20, ge=1)
    max_pdf_pages: int = Field(default=500, ge=1)

    # Локализация, безопасное обогащение и лимиты AI-бюджета
    default_ui_locale: Literal["ru", "en", "zh-CN"] = "ru"
    external_search_enabled: bool = True
    ai_attribute_generation_enabled: bool = False
    max_ai_budget_per_job: float = Field(default=5.0, ge=0.0)
    ai_budget_currency: str = "USD"

    # Настройки Telegram Bot API и Mini App
    telegram_bot_token: str = ""
    telegram_webapp_url: str = "http://localhost:5173"
    telegram_mode: Literal["polling", "webhook", "disabled"] = "polling"

    # Секреты внешних провайдеров (заполняются только через окружение)
    gemini_api_key: str = ""
    openrouter_api_key: str = ""
    wb_sandbox_content_token: str = ""
    wb_sandbox_prices_token: str = ""

    # Локальный пакет MPA Benchmark (вне git); реестр версий — Google Sheets
    mpa_benchmark_root: str = ".local/mpa-benchmark"
    mpa_benchmark_registry_url: str = (
        "https://docs.google.com/spreadsheets/d/1VKc3jbUEE4bjr0chWQXiZfEnXOIOUG7UtLtn2z2p0RY/edit"
    )
    mpa_benchmark_skip_human_gates: bool = False

    # OCR/Layout: Paddle primary, Docling fallback-only (auto). См. parsers/ocr_router.py
    ocr_engine_mode: Literal["auto", "paddle", "docling"] = "auto"
    ocr_primary: Literal["paddle"] = "paddle"
    ocr_fallback: Literal["docling"] = "docling"
    ocr_native_char_threshold: int = Field(default=200, ge=0)
    ocr_empty_min_chars: int = Field(default=1, ge=0)

    @property
    def cors_origin_list(self) -> list[str]:
        """Возвращает очищенный список разрешённых CORS-источников."""
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Возвращает кешированный экземпляр конфигурации приложения."""
    return Settings()
