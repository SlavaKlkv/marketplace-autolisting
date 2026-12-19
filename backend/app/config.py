"""Конфигурация приложения Marketplace AutoListing из переменных окружения."""

from functools import lru_cache
import os
from typing import Literal

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


def _split_csv(raw: str) -> list[str]:
    """Разбивает строку через запятую в список непустых значений в нижнем регистре."""
    return [item.strip().lower() for item in raw.split(",") if item.strip()]


class Settings(BaseSettings):
    """Параметры запуска API, воркеров, хранилищ и лимитов обработки."""

    model_config = SettingsConfigDict(
        # Хост: environments/host/.env; в Docker переменные уже в окружении контейнера.
        env_file=("environments/host/.env", ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = "Marketplace AutoListing"
    environment: Literal["dev", "test", "prod"] = "dev"
    log_level: str = "INFO"
    log_format: Literal["auto", "console", "json"] = "auto"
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
    s3_source_retention_days: int = Field(default=30, ge=0, le=3650)
    multipart_threshold_mib: int = Field(default=20, ge=5)

    # Антивирусная проверка ClamAV до допуска файла в pipeline
    clamav_host: str = "clamav"
    clamav_port: int = Field(default=3310, ge=1, le=65535)
    # Должен покрывать стрим до max_file_size_mib и сканирование (см. clamd ReadTimeout).
    clamav_timeout_seconds: int = Field(default=600, ge=5)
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

    # Stage 4: SAFE_ENRICHMENT — allow/deny-листы доменов (через запятую), поиск и лимиты загрузки
    enrichment_search_api_key: str = ""
    enrichment_search_url: str = "https://api.tavily.com/search"
    enrichment_searxng_url: str = ""
    enrichment_search_timeout_seconds: float = Field(default=10.0, gt=0)
    enrichment_domain_allowlist: str = ""
    enrichment_domain_denylist: str = ""
    enrichment_fetch_max_bytes: int = Field(default=1048576, ge=1024)
    enrichment_fetch_timeout_seconds: float = Field(default=10.0, gt=0)
    enrichment_max_results: int = Field(default=5, ge=1, le=20)

    # Stage 4: пороги дедупликации товаров (автопредложение и ручной review)
    match_auto_threshold: float = Field(default=0.92, ge=0.0, le=1.0)
    match_review_threshold: float = Field(default=0.75, ge=0.0, le=1.0)

    # Кросс-документное сопоставление товаров из разных файлов одной задачи
    # (слияние дублей по SKU/GTIN/названию/фото и SKU-reconcile медиа). По умолчанию выключено.
    # Внутри одного документа сопоставление работает всегда (match_and_merge_within_document).
    cross_document_match_enabled: bool = Field(
        default=False,
        validation_alias=AliasChoices("cross_document_match_enabled", "product_match_enabled"),
    )

    # Stage 5: профили контента, внутренняя админ-панель и валютные курсы
    content_profile_code: str = "default"
    content_profiles_dir: str = "/app/configs/content_profiles"
    currencies_dir: str = "/app/configs/currencies"
    currency_catalog_code: str = "default"
    # Пустой токен: админ-API открыт во всех окружениях; при заданном — заголовок X-Admin-Token
    admin_api_token: str = ""
    # Токен доступа к облачным LLM/VLM (заголовок X-AI-Token). В prod пустой = AI закрыт (базовый режим).
    ai_access_token: str = ""
    fx_provider_url: str = (
        "https://open.er-api.com/v6/latest/{base},"
        "https://api.frankfurter.app/latest,"
        "https://cdn.jsdelivr.net/npm/@fawazahmed0/currency-api@latest/v1/currencies/{base_lower}.json"
    )
    # Хаб USD → все enabled-валюты из configs/currencies; кросс считается через USD
    fx_static_rates: str = (
        "USD:RUB=82.58,USD:EUR=0.9265,USD:CNY=6.69,USD:KZT=470.39,USD:GBP=0.7739,"
        "USD:SGD=1.2965,USD:HKD=7.8307,USD:AED=3.6725,USD:TRY=51.2038,USD:INR=92.5739,"
        "USD:JPY=161.3244,USD:KRW=1325.4869,USD:CAD=1.4369,USD:AUD=1.5330"
    )

    # Настройки Telegram Bot API и Mini App
    telegram_bot_token: str = ""
    telegram_webapp_url: str = "http://localhost:5173"
    telegram_mode: Literal["polling", "webhook", "disabled"] = "polling"
    # Лимит скачивания через Bot API getFile (обычно 20 MiB; local Bot API — выше)
    telegram_bot_download_limit_mib: int = Field(default=20, ge=1)

    # Облачные VLM: Gemini API и OpenRouter (приоритетная цепочка с авто-подбором free-моделей)
    gemini_api_key: str = ""
    gemini_base_url: str = "https://generativelanguage.googleapis.com/v1beta"
    openrouter_api_key: str = ""
    openrouter_chat_completions_url: str = "https://openrouter.ai/api/v1/chat/completions"
    # Текстовая модель для Card Content / правок пользователя (пусто — детерминированный генератор)
    openrouter_text_model: str = "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning:free"
    text_model_priority: str = ""
    vlm_model_priority: str = (
        "openrouter:nvidia/nemotron-3.5-super-vl:free,"
        "openrouter:google/gemma-4-31b-it:free,"
        "gemini:gemini-3.8-flash,"
        "gemini:gemini-4-hydrogen"
    )
    openrouter_discover_free: bool = True
    openrouter_discover_free_limit: int = Field(default=3, ge=0)
    openrouter_models_cache_seconds: int = Field(default=900, ge=60)
    openrouter_auto_free_fallback: bool = True
    openrouter_auto_free_attempts: int = Field(default=1, ge=0)
    openrouter_free_timeout_seconds: float = Field(default=30.0, gt=0)
    llm_cooldown_seconds: float = Field(default=30.0, ge=1.0)
    llm_timeout_cooldown_seconds: float = Field(default=90.0, ge=1.0)
    llm_request_timeout_seconds: float = Field(default=60.0, gt=0)
    vlm_concurrency: int = Field(default=3, ge=1, le=8)
    vlm_max_resume_attempts: int = Field(default=3, ge=0)
    vlm_max_consecutive_failures: int = Field(default=5, ge=1)
    vlm_stage_max_seconds: int = Field(default=1200, ge=60)

    # Защита HTTP API от перегрузки: rate limiting по клиенту и лимиты бурста.
    # Входящий rate limiting (middleware по клиенту IP/токен, окно в секундах).
    # Пусто/не задано — авто: включён в dev/prod и выключен в test (чтобы не ломать unit-тесты).
    # Явно `true`/`false` переопределяет авто-режим.
    api_rate_limit_enabled: bool | None = None
    api_rate_limit_window_seconds: int = Field(default=60, ge=1)
    # Отдельные лимиты запросов за окно: общий API, тяжёлые операции и health-пробы.
    api_rate_limit_default: int = Field(default=300, ge=1, le=100_000)
    # Тяжёлые операции (uploads, bulk, review, media, regenerate, exports, marketplace, admin)
    # считаются по более тесной корзине, но 120/мин на клиента не упирается в массовую
    # публикацию/экспорт одной кампании.
    api_rate_limit_heavy: int = Field(default=120, ge=1, le=100_000)
    # Максимальный размер тела запроса (JSON/формы) до чтения, чтобы не читать гигантские payload'ы.
    api_max_body_bytes: int = Field(default=4 * 1024 * 1024, ge=1024)
    # Сколько одновременных in-flight запросов принимает API (защита БД/CPU от бурста).
    api_max_inflight_requests: int = Field(default=200, ge=1)
    # Пути, которым разрешён размер тела больше общего лимита (загрузка фото через raw body);
    # фактический лимит всё равно проверяет обработчик (`max_file_size_mib`).
    api_body_limit_exempt_paths: str = "/cards/"
    # Какие роуты/методы считаются тяжёлыми (участки URL через запятую).
    api_heavy_path_substrings: str = (
        "/uploads,/cards/bulk,/cards/review,/review/bulk,/media,/regenerate,/clarifications,"
        "/requests,/exports,/marketplace,/admin,/restore,/preflight,/merge,/fx-snapshot"
    )

    # Пул SQLAlchemy: ограничивает число одновременных соединений с Postgres (защита БД от бурста).
    # Для SQLite-URL (unit-тесты) параметры пула не применяются.
    db_pool_size: int = Field(default=10, ge=1)
    db_max_overflow: int = Field(default=20, ge=0)

    # Дедлайны и таймауты обработки: задача не должна висеть вечно.
    # Максимальный wall-clock задачи от created_at (сутки), включая тяжёлые файлы и цепочку моделей.
    job_max_wall_seconds: int = Field(default=86_400, ge=60)
    # Дедлайн ожидания загрузки: SCANNING/AWAITING_UPLOAD без движения (минуты).
    job_upload_deadline_minutes: int = Field(default=30, ge=1)
    # Максимальный возраст задачи в AWAITING_AI_DECISION/PAUSED (минуты).
    job_waiting_deadline_minutes: int = Field(default=10_080, ge=1)
    # Порог «потерянного воркера» для PROCESSING/RETRYING_FILES (минуты).
    job_worker_lost_minutes: int = Field(default=15, ge=1)
    # Retention загрузок: через N дней без активности задача уходит в архив (скрывается из списка),
    # ещё через M дней после архивации физически удаляется каскадно (0 — выключено).
    job_archive_days: int = Field(default=90, ge=0)
    job_purge_days: int = Field(default=365, ge=0)

    # Локальные VLM (заготовка LocalVisionModelProvider: Ollama / vLLM)
    local_vision_enabled: bool = False
    local_vision_provider: Literal["ollama", "vllm"] = "ollama"
    local_vision_base_url: str = "http://127.0.0.1:11434/v1"
    local_vision_api_key: str = ""
    local_vision_model: str = ""

    # WooCommerce (локальный магазин DEV)
    woocommerce_base_url: str = "http://woocommerce"
    woocommerce_public_url: str = "http://localhost:8081"
    woocommerce_username: str = ""
    woocommerce_app_password: str = ""
    woocommerce_credentials_file: str = "/run/woocommerce/credentials.json"
    woocommerce_currency: str = "RUB"
    woocommerce_http_timeout_seconds: float = Field(default=20.0, gt=0)

    # Лимит карточек при подготовке после parse (0 — без ограничения)
    pipeline_max_cards: int = Field(default=0, ge=0, le=5000)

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
    def effective_text_model_priority(self) -> str:
        """Возвращает TEXT_MODEL_PRIORITY или откатывается к VLM_MODEL_PRIORITY, если он не задан."""
        return self.text_model_priority.strip() or self.vlm_model_priority

    @property
    def vlm_primary_model(self) -> str:
        """Возвращает первую модель из приоритетной цепочки VLM_MODEL_PRIORITY."""
        for token in self.vlm_model_priority.split(","):
            part = token.strip()
            if not part:
                continue
            if ":" in part:
                _, model = part.split(":", 1)
                model = model.strip()
            else:
                model = part
            if model:
                return model
        return "openrouter/free"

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

    @property
    def api_rate_limit_active(self) -> bool:
        """Итоговое решение: rate limit включён, если не выключен явно и среда не `test`.

        Под pytest (переменная `PYTEST_CURRENT_TEST`) лимит тоже выключен, даже если
        хост-`.env` резолвится как `dev`: иначе массовые TestClient-запросы получили бы 429.
        """
        if self.api_rate_limit_enabled is not None:
            return self.api_rate_limit_enabled
        if os.environ.get("PYTEST_CURRENT_TEST"):
            return False
        return self.environment != "test"

    @property
    def api_heavy_paths(self) -> list[str]:
        """Возвращает нормализованные фрагменты путей тяжёлых эндпоинтов."""
        return [item.strip().lower() for item in self.api_heavy_path_substrings.split(",") if item.strip()]

    @property
    def api_body_exempt_paths(self) -> list[str]:
        """Возвращает подстроки путей, исключённых из общего лимита размера тела."""
        return [item.strip().lower() for item in self.api_body_limit_exempt_paths.split(",") if item.strip()]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Возвращает кешированный экземпляр конфигурации приложения."""
    return Settings()
