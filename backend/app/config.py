"""Конфигурация приложения Marketplace AutoListing из переменных окружения."""

from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


def _split_csv(raw: str) -> list[str]:
    """Разбивает строку через запятую в список непустых значений в нижнем регистре."""
    return [item.strip().lower() for item in raw.split(",") if item.strip()]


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
    rabbitmq_url: str = "amqp://guest:guest@rabbitmq:5672/%2F"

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
    # Должен покрывать стрим до max_file_size_mib и сканирование (см. clamd ReadTimeout).
    clamav_timeout_seconds: int = Field(default=300, ge=5)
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

    # Stage 4: лимиты детерминированного оркестратора агентов
    agent_max_steps: int = Field(default=20, ge=1)
    agent_max_model_calls: int = Field(default=30, ge=0)
    agent_max_tool_calls: int = Field(default=50, ge=0)

    # Stage 4: SAFE_ENRICHMENT — allow/deny-листы доменов (через запятую) и лимиты загрузки
    enrichment_domain_allowlist: str = ""
    enrichment_domain_denylist: str = ""
    enrichment_fetch_max_bytes: int = Field(default=1048576, ge=1024)
    enrichment_fetch_timeout_seconds: float = Field(default=10.0, gt=0)
    enrichment_max_results: int = Field(default=5, ge=1, le=20)

    # Stage 4: пороги дедупликации товаров (автопредложение и ручной review)
    match_auto_threshold: float = Field(default=0.92, ge=0.0, le=1.0)
    match_review_threshold: float = Field(default=0.75, ge=0.0, le=1.0)

    # Stage 5: профили контента, внутренняя админ-панель и валютные курсы
    content_profile_code: str = "default"
    content_profiles_dir: str = "/app/configs/content_profiles"
    # Пустой токен: в dev/test админ-API открыт, в prod закрыт; при заданном — заголовок X-Admin-Token
    admin_api_token: str = ""
    fx_provider_url: str = ""
    fx_static_rates: str = "USD:RUB=90,USD:CNY=7.2,EUR:USD=1.08,EUR:RUB=97,CNY:RUB=12.5"

    # Настройки Telegram Bot API и Mini App
    telegram_bot_token: str = ""
    telegram_webapp_url: str = "http://localhost:5173"
    telegram_mode: Literal["polling", "webhook", "disabled"] = "polling"

    # Облачные VLM через OpenRouter (Stage 3.2: Super VL primary, Nano Omni spare)
    openrouter_api_key: str = ""
    openrouter_chat_completions_url: str = "https://openrouter.ai/api/v1/chat/completions"
    openrouter_nemotron_super_vl_model: str = "nvidia/nemotron-3.5-super-vl:free"
    openrouter_nemotron_nano_omni_model: str = "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning:free"
    vlm_primary_provider: Literal["openrouter", "local"] = "openrouter"
    vlm_primary_model: str = "nvidia/nemotron-3.5-super-vl:free"
    vlm_fallback_provider: Literal["openrouter", "local"] = "openrouter"
    vlm_fallback_model: str = "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning:free"

    # Локальные VLM (заготовка LocalVisionModelProvider: Ollama / vLLM)
    local_vision_enabled: bool = False
    local_vision_provider: Literal["ollama", "vllm"] = "ollama"
    local_vision_base_url: str = "http://127.0.0.1:11434/v1"
    local_vision_api_key: str = ""
    local_vision_model: str = ""

    # eBay Sandbox (Этап 7)
    ebay_env: Literal["sandbox", "production"] = "sandbox"
    ebay_sandbox_client_id: str = ""
    ebay_sandbox_client_secret: str = ""
    ebay_sandbox_dev_id: str = ""
    ebay_sandbox_redirect_uri: str = ""
    ebay_sandbox_refresh_token: str = ""
    ebay_sandbox_marketplace_id: str = "EBAY_US"
    ebay_http_timeout_seconds: float = Field(default=15.0, gt=0)
    ebay_media_min_remaining_seconds: int = Field(default=900, ge=0)
    ebay_rate_limit_per_second: int = Field(default=10, ge=1)
    ebay_rate_limit_per_day: int = Field(default=5000, ge=1)
    ebay_sandbox_fulfillment_policy_id: str = ""
    ebay_sandbox_payment_policy_id: str = ""
    ebay_sandbox_return_policy_id: str = ""
    ebay_sandbox_merchant_location_key: str = ""

    # Автопродолжение пайплайна после parse: карточки → export → publish/dry-run
    pipeline_auto_approve: bool = True
    pipeline_auto_publish: bool = True
    pipeline_max_cards: int = Field(default=50, ge=1, le=500)
    pipeline_default_quantity: int = Field(default=1, ge=1)
    pipeline_placeholder_image_urls: str = "https://via.placeholder.com/800x800.png?text=Catalog"

    # Этап 6: каталог YAML/JSON-шаблонов MarketplaceListingMapping (пусто — стандартные расположения)
    export_mappings_dir: str = ""

    # Путь к пакету MPA Benchmark; реестр версий — Google Sheets
    qixin_corpus_root: str = ""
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
    def pipeline_image_urls(self) -> list[str]:
        """URL изображений-заглушек для ListingDraft (через запятую в env)."""
        return [item.strip() for item in self.pipeline_placeholder_image_urls.split(",") if item.strip()]

    @property
    def enrichment_allowlist(self) -> list[str]:
        """Возвращает нормализованный allowlist доменов обогащения."""
        return _split_csv(self.enrichment_domain_allowlist)

    @property
    def enrichment_denylist(self) -> list[str]:
        """Возвращает нормализованный denylist доменов обогащения."""
        return _split_csv(self.enrichment_domain_denylist)

    @property
    def cors_origin_list(self) -> list[str]:
        """Возвращает очищенный список разрешённых CORS-источников."""
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Возвращает кешированный экземпляр конфигурации приложения."""
    return Settings()
