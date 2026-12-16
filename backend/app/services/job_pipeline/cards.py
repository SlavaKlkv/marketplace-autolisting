"""Сбор подтверждённых фактов и генерация карточек этапа card_content."""

from __future__ import annotations

from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
import re
from typing import Any, Literal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.card_content import CATEGORY_FIELD_ALIASES, CardContentAgent, ProviderCardGenerator
from app.agents.contracts import CardContentInput, CardContentResult
from app.config import Settings
from app.domain.normalization import format_money_amount
from app.enrichment.safe_enrichment import SafeEnrichmentService
from app.enrichment.url_policy import UrlPolicy
from app.logging_config import get_logger
from app.models import (
    FieldReviewItem,
    ProcessingJob,
    ProcessingStageRun,
    Product,
    ProductCard,
    ProductMedia,
    ProductVariant,
)
from app.providers.contracts import ModelProvider
from app.providers.openrouter import OpenRouterChatProvider
from app.providers.page_fetcher import PolicyPageFetcher
from app.providers.text_router import ResilientTextRouter
from app.providers.usage import drain_provider_usage
from app.providers.web_search import build_search_provider
from app.schemas.enums import ProductEntityRole, StageRunStatus, WorkflowStatus
from app.services.ai_budget import AIBudgetService
from app.services.card_versioning import create_card, refresh_job_review_status
from app.services.content_profile import ContentProfileContract, resolve_content_profile_for_settings
from app.services.job_pipeline.matching import choose_primary_media_id
from app.services.job_pipeline.media_reconcile import is_card_suppressed
from app.services.job_pipeline.stages import (
    commit_if_enabled,
    finish_stage,
    is_stale_stage_run,
    start_stage,
)
from app.services.localization import ProviderTextTranslator, build_locales

logger = get_logger(__name__)

_CARDABLE_ROLES = frozenset(
    {
        ProductEntityRole.STANDALONE_SELLABLE.value,
        ProductEntityRole.BUNDLE.value,
        # MODEL тоже получает карточку (через первый вариант) — оставляем совместимость
        ProductEntityRole.MODEL.value,
    }
)


def _is_thin_image_stub(*, sku: str, title: str, has_price: bool) -> bool:
    """IMG#### без цены и без осмысленного названия — провал VLM, не карточка.

    P#### (скан страницы) и фото с человекочитаемым stem (`modern_chair`) оставляем
    на review: это осознанные заглушки пайплайна, а не мусор после пустого VLM.
    """
    if has_price:
        return False
    if not re.fullmatch(r"IMG\d{4,}", sku.strip(), flags=re.IGNORECASE):
        return False
    cleaned = " ".join(title.replace("_", " ").replace("-", " ").split())
    if not cleaned or cleaned.casefold() == sku.casefold():
        return True
    # «ru ar» / «ab cd» — короткий OCR-мусор имени файла, не товарный заголовок.
    if sum(len(token) for token in cleaned.split()) <= 4:
        return True
    return False


def _is_card_eligible(product: Product, facts: dict[str, Any]) -> bool:
    """Отсекает media-only / пустые служебные сущности без коммерческого содержимого."""
    if is_card_suppressed(product):
        return False
    role = (product.entity_role or "").strip()
    if role and role not in _CARDABLE_ROLES:
        return False
    title = str(facts.get("title") or "").strip()
    sku = str(facts.get("sku") or product.source_product_code or "").strip()
    has_price = product.source_price_amount is not None or facts.get("price") not in (None, "")
    if sku and _is_thin_image_stub(sku=sku, title=title, has_price=has_price):
        return False
    # Нет названия из источника и нет цены — нечего продавать (типичный orphan variant/accessory).
    if not product.title_raw and not product.title_normalized and not has_price:
        # fallback title из одного SKU (AUD-001-A) не считаем достаточным
        if not title or title == sku:
            return False
    return bool(title)


def build_text_provider(
    settings: Settings,
    *,
    tier: Literal["standard", "heavy"] = "standard",
) -> ModelProvider | None:
    """Создаёт текстовый роутер по `TEXT_MODEL_PRIORITY` (с откатом на `VLM_MODEL_PRIORITY`)."""
    if not settings.openrouter_text_model.strip() and not settings.gemini_api_key.strip():
        return None
    router = ResilientTextRouter(
        gemini_api_key=settings.gemini_api_key,
        gemini_base_url=settings.gemini_base_url,
        openrouter_api_key=settings.openrouter_api_key,
        openrouter_url=settings.openrouter_chat_completions_url,
        model_priority=settings.effective_text_model_priority,
        openrouter_fallback_model=settings.openrouter_text_model,
        discover_free=settings.openrouter_discover_free,
        discover_free_limit=settings.openrouter_discover_free_limit,
        auto_free_fallback=settings.openrouter_auto_free_fallback,
        auto_free_attempts=settings.openrouter_auto_free_attempts,
        models_cache_seconds=settings.openrouter_models_cache_seconds,
        models_redis_url=settings.redis_url,
        default_tier=tier,
        timeout_seconds=settings.llm_request_timeout_seconds,
        free_timeout_seconds=settings.openrouter_free_timeout_seconds,
        cooldown_seconds=settings.llm_cooldown_seconds,
        timeout_cooldown_seconds=settings.llm_timeout_cooldown_seconds,
        openrouter_cls=OpenRouterChatProvider,
        request_limit_redis_url=settings.redis_url,
    )
    if router.has_candidates:
        return router
    return None


def build_category_enrichment_service(settings: Settings) -> SafeEnrichmentService | None:
    """Создаёт `SafeEnrichmentService` для поиска категорий в открытых источниках."""
    if not settings.external_search_enabled or (
        not settings.enrichment_search_api_key.strip() and not settings.enrichment_searxng_url.strip()
    ):
        return None
    policy = UrlPolicy()
    return SafeEnrichmentService(
        search=build_search_provider(settings),
        fetcher=PolicyPageFetcher(policy),
        policy=policy,
        external_search_enabled=settings.external_search_enabled,
        field_aliases=CATEGORY_FIELD_ALIASES,
    )


def build_card_agent(
    settings: Settings,
    profile: ContentProfileContract,
    *,
    deterministic: bool = False,
    provider_override: ModelProvider | None = None,
    tier: Literal["standard", "heavy"] = "standard",
) -> CardContentAgent:
    """Создаёт CardContentAgent с веб-обогащением категорий и OpenRouter/детерминированным фолбэком."""
    provider = None if deterministic else provider_override or build_text_provider(settings, tier=tier)
    enrichment_service = None if deterministic else build_category_enrichment_service(settings)
    if provider is not None:
        return CardContentAgent(
            profile=profile,
            generator=ProviderCardGenerator(provider),
            enrichment_service=enrichment_service,
            strict_provider_failures=True,
        )
    return CardContentAgent(profile=profile, enrichment_service=enrichment_service)


def _fallback_title(product: Product, code: str | None) -> str | None:
    """Заголовок из бренда и модели/SKU, когда исходного названия нет."""
    fallback_parts = [part for part in (product.brand_name, product.manufacturer_model_code or code) if part]
    return " ".join(fallback_parts) if fallback_parts else None


def _merge_attribute_facts(facts: dict[str, Any], attr_source: Any) -> None:
    """Дописывает в facts строковые/числовые атрибуты варианта и товара (без служебных ключей)."""
    if not isinstance(attr_source, dict):
        return
    for key, value in attr_source.items():
        # Служебные ключи пайплайна (`_sheet_role`) не должны попадать в факты карточки.
        if key.startswith("_") or key == "sheet_role_hint" or key in facts or value is None:
            continue
        if isinstance(value, str):
            cleaned = value.strip()
            if cleaned:
                facts[key] = cleaned
        elif isinstance(value, (int, float, bool)):
            facts[key] = value


def facts_for_product(product: Product, variant: ProductVariant | None) -> dict[str, Any]:
    """Собирает словарь подтверждённых фактов для карточки из товара и варианта."""
    facts: dict[str, Any] = {}
    code = (variant.source_product_code if variant else None) or product.source_product_code
    title = (variant.title_raw if variant and variant.title_raw else None) or product.title_raw
    title = title or product.title_normalized or _fallback_title(product, code)
    if title:
        facts["title"] = title
    if product.brand_name:
        facts["brand"] = product.brand_name
    if code:
        facts["sku"] = code
        facts["source_product_code"] = code
    gtin = (variant.gtin if variant else None) or product.gtin
    if gtin:
        facts["gtin"] = gtin
    amount = (variant.source_price_amount if variant and variant.source_price_amount is not None else None) or (
        product.source_price_amount
    )
    currency = (variant.source_price_currency if variant and variant.source_price_currency else None) or (
        product.source_price_currency
    )
    if amount is not None:
        facts["price"] = format_money_amount(amount, currency)
    if currency:
        facts["currency"] = currency
    if product.manufacturer_model_code:
        facts["model_code"] = product.manufacturer_model_code
    # description/category и прочие колонки строки лежат в attributes варианта —
    # без них генератор подставляет title в description и UI показывает дубль.
    _merge_attribute_facts(facts, product.attributes)
    if variant is not None:
        _merge_attribute_facts(facts, variant.attributes)
    return facts


def _extract_product_ambiguities(product: Product, variant: ProductVariant | None) -> list[dict[str, Any]]:
    """Извлекает нормализованные семантические неоднозначности из атрибутов товара/варианта."""
    items: list[dict[str, Any]] = []
    for attr_source in (product.attributes, variant.attributes if variant else None):
        if not isinstance(attr_source, dict):
            continue
        raw = attr_source.get("ambiguities")
        if not isinstance(raw, list):
            continue
        for entry in raw:
            if isinstance(entry, dict) and entry.get("field") and entry.get("question"):
                items.append(entry)
    return items


def _actionable_ambiguity_candidate(entry: dict[str, Any]) -> str | None:
    """Возвращает значение кандидата для review, либо `None`, если применять нечего.

    Голые «missing required» (пустой `default_choice` и без `options`) остаются в
    readiness / ProcessingIssue и не попадают в «Предложения по улучшению».
    """
    options = [str(opt).strip() for opt in (entry.get("options") or []) if str(opt).strip()]
    default_choice = str(entry.get("default_choice") or (options[0] if options else "")).strip()
    return default_choice or None


def _create_ambiguity_review_items(
    session: Session,
    *,
    job_id: UUID,
    card: ProductCard,
    ambiguities: list[dict[str, Any]],
    seen_keys: set[tuple[str, str, str]],
) -> int:
    """Создаёт `FieldReviewItem` только по actionable-кандидатам (есть значение/варианты)."""
    created = 0
    for entry in ambiguities:
        category = str(entry.get("category") or "term_ambiguity").strip().lower()
        field = str(entry.get("field") or "").strip()[:128]
        question = str(entry.get("question") or "").strip()
        if not field or not question:
            continue
        candidate_value = _actionable_ambiguity_candidate(entry)
        if candidate_value is None:
            continue
        dedup_key = (category, field.lower(), question.lower())
        if dedup_key in seen_keys:
            continue
        seen_keys.add(dedup_key)
        severity = str(entry.get("severity") or "advisory").strip().lower()
        options = [str(opt).strip() for opt in (entry.get("options") or []) if str(opt).strip()]
        options_suffix = f" (варианты: {', '.join(options)})" if options else ""
        session.add(
            FieldReviewItem(
                processing_job_id=job_id,
                product_card_id=card.id,
                target_field=field,
                status="PENDING",
                reason=f"[{severity}:{category}] {question}{options_suffix}",
                candidate_value=candidate_value,
            )
        )
        created += 1
    return created


def collect_card_targets(
    session: Session,
    *,
    job_id: UUID,
    max_cards: int,
) -> list[tuple[Product, ProductVariant | None, dict[str, Any]]]:
    """Собирает цели генерации карточек, загружая варианты одним батч-запросом (без N+1)."""
    products = list(
        session.execute(
            select(Product).where(Product.processing_job_id == job_id).order_by(Product.created_at)
        ).scalars()
    )
    if not products:
        return []

    product_ids = [product.id for product in products]
    variants_by_product: dict[UUID, list[ProductVariant]] = defaultdict(list)
    for variant in session.execute(
        select(ProductVariant).where(ProductVariant.product_id.in_(product_ids)).order_by(ProductVariant.created_at)
    ).scalars():
        variants_by_product[variant.product_id].append(variant)

    existing_card_keys = set(
        session.execute(
            select(ProductCard.product_id, ProductCard.variant_id).where(
                ProductCard.processing_job_id == job_id,
                ProductCard.is_latest.is_(True),
            )
        ).all()
    )

    card_targets: list[tuple[Product, ProductVariant | None, dict[str, Any]]] = []
    for product in products:
        variants = variants_by_product.get(product.id, [])
        # description/category лежат в attributes варианта — без него facts теряют
        # текст и генератор дублирует title в description.
        targets: list[tuple[Product, ProductVariant | None]] = [(product, variants[0] if variants else None)]
        for product_row, target_variant in targets:
            variant_id = target_variant.id if target_variant else None
            if (product_row.id, variant_id) in existing_card_keys:
                continue
            facts = facts_for_product(product_row, target_variant)
            if not _is_card_eligible(product_row, facts):
                continue
            card_targets.append((product_row, target_variant, facts))
            if max_cards > 0 and len(card_targets) >= max_cards:
                return card_targets
    return card_targets


def _stage_checkpoints(created: int, total: int) -> dict[str, int]:
    """Checkpoint прогресса генерации карточек."""
    return {"items_done": created, "items_total": total, "cards": created}


def _load_primary_media(
    session: Session, card_targets: list[tuple[Product, ProductVariant | None, dict[str, Any]]]
) -> dict[UUID, list[ProductMedia]]:
    """Подгружает media всех целевых товаров одним запросом."""
    media_by_product: dict[UUID, list[ProductMedia]] = defaultdict(list)
    if not card_targets:
        return media_by_product
    target_product_ids = {product_row.id for product_row, _, _ in card_targets}
    for media_row in session.execute(
        select(ProductMedia).where(ProductMedia.product_id.in_(target_product_ids)).order_by(ProductMedia.created_at)
    ).scalars():
        if media_row.product_id is not None:
            media_by_product[media_row.product_id].append(media_row)
    return media_by_product


def _prepare_card(
    *,
    settings: Settings,
    profile: ContentProfileContract,
    deterministic: bool,
    provider: ModelProvider | None,
    job_id: UUID,
    job_instructions: str | None,
    target_locale: str,
    target: tuple[UUID, UUID | None, dict[str, Any], UUID | None],
) -> tuple[CardContentResult, list[dict[str, Any]]]:
    """Генерирует карточку и локали для одной цели (выполняется в пуле потоков)."""
    product_id, variant_id, facts, primary_media_id = target
    agent = build_card_agent(settings, profile, deterministic=deterministic, provider_override=provider)
    generated_card = agent.run(
        CardContentInput(
            processing_job_id=job_id,
            product_id=product_id,
            variant_id=variant_id,
            confirmed_facts=facts,
            fact_origins={key: "SOURCE_DOCUMENT" for key in facts},
            task_instructions=job_instructions,
        ),
        locale=target_locale,
    )
    if primary_media_id is not None:
        media_cfg = dict(generated_card.card.payload.get("media") or {})
        if not media_cfg.get("primary"):
            generated_card.card.payload["media"] = {
                "primary": str(primary_media_id),
                "excluded": list(media_cfg.get("excluded") or []),
            }
    translator = ProviderTextTranslator(provider) if provider is not None else None
    locales = build_locales(
        generated_card.card.payload,
        profile=profile,
        translator=translator,
        target_locales=[target_locale] if provider is not None else None,
    )
    return generated_card, locales


def _target_locale(job: ProcessingJob, settings: Settings, profile: ContentProfileContract) -> str:
    """Локаль генерации: из snapshot задачи, иначе настройка по умолчанию."""
    snapshot_locale = (job.settings_snapshot or {}).get("locale")
    preferred_locale = snapshot_locale if isinstance(snapshot_locale, str) else settings.default_ui_locale
    return preferred_locale if preferred_locale in profile.config.locales else profile.config.locales[0]


def _store_generated_card(
    session: Session,
    *,
    job_id: UUID,
    card_run: Any,
    created_cards: list[ProductCard],
    generated_card: CardContentResult,
    locales: list[dict[str, Any]],
    product_id: UUID,
    variant_id: UUID | None,
    ambiguities_by_product: dict[UUID, list[dict[str, Any]]],
    seen_ambiguity_keys: set[tuple[str, str, str]],
    provider: ModelProvider | None,
    idx: int,
    total_cards: int,
    commit_progress: bool,
) -> None:
    """Сохраняет карточку, ambiguities, расход AI и публикует прогресс."""
    card = create_card(
        session,
        processing_job_id=job_id,
        contract=generated_card.card,
        locales=locales,
        product_id=product_id,
        variant_id=variant_id,
    )
    created_cards.append(card)
    _create_ambiguity_review_items(
        session,
        job_id=job_id,
        card=card,
        ambiguities=ambiguities_by_product.get(product_id, []),
        seen_keys=seen_ambiguity_keys,
    )
    budget = AIBudgetService(session)
    for usage in drain_provider_usage(provider):
        budget.log_usage(processing_job_id=job_id, operation="card_content", usage=usage)
    card_run.checkpoint = _stage_checkpoints(idx, total_cards)
    commit_if_enabled(session, commit_progress)


def _finish_stage_on_control_error(
    session: Session,
    *,
    card_run: Any,
    created_cards: list[ProductCard],
    total_cards: int,
    error: Exception,
    commit_progress: bool,
) -> None:
    """Закрывает стадию при pause/stop/cancel по типу управляющего исключения."""
    from app.services.cancellation import OperationPausedError, OperationStoppedError

    checkpoint = _stage_checkpoints(len(created_cards), total_cards)
    if isinstance(error, OperationPausedError):
        finish_stage(card_run, status=StageRunStatus.PAUSED, checkpoint=checkpoint)
    elif isinstance(error, OperationStoppedError):
        card_run.error_code = "STOPPED_BY_USER"
        finish_stage(
            card_run,
            status=StageRunStatus.SUCCEEDED if created_cards else StageRunStatus.FAILED,
            checkpoint=checkpoint,
        )
    else:
        card_run.error_code = "CANCELLED"
        finish_stage(card_run, status=StageRunStatus.FAILED, checkpoint=checkpoint)
    commit_if_enabled(session, commit_progress)


def _run_generation_loop(
    session: Session,
    settings: Settings,
    *,
    job: ProcessingJob,
    job_id: UUID,
    card_run: Any,
    prepared_targets: list[tuple[UUID, UUID | None, dict[str, Any], UUID | None]],
    total_cards: int,
    profile: ContentProfileContract,
    deterministic: bool,
    provider: ModelProvider | None,
    job_instructions: str | None,
    target_locale: str,
    ambiguities_by_product: dict[UUID, list[dict[str, Any]]],
    seen_ambiguity_keys: set[tuple[str, str, str]],
    created_cards: list[ProductCard],
    commit_progress: bool,
) -> None:
    """Параллельно генерирует карточки (сетевые вызовы) и последовательно пишет их в БД."""
    from app.services.cancellation import (
        OperationCancelledError,
        OperationPausedError,
        OperationStoppedError,
        get_cancellation_registry,
    )

    control_registry = get_cancellation_registry(settings.redis_url)

    def _check_lifecycle() -> None:
        control_registry.check_control_flags(str(job_id), "card_content")
        session.refresh(job, attribute_names=["workflow_status"])
        if job.workflow_status == WorkflowStatus.PAUSED.value:
            raise OperationPausedError(stage="card_content", job_id=str(job_id))
        if job.workflow_status == WorkflowStatus.CANCELLED.value:
            raise OperationCancelledError(stage="card_content", job_id=str(job_id))

    # Два сетевых запроса одновременно; запись в БД остаётся последовательной.
    concurrency = 2 if provider is not None else 1
    try:
        with ThreadPoolExecutor(max_workers=concurrency) as executor:
            for offset in range(0, total_cards, concurrency):
                _check_lifecycle()
                batch = prepared_targets[offset : offset + concurrency]
                futures = [
                    executor.submit(
                        _prepare_card,
                        settings=settings,
                        profile=profile,
                        deterministic=deterministic,
                        provider=provider,
                        job_id=job_id,
                        job_instructions=job_instructions,
                        target_locale=target_locale,
                        target=target,
                    )
                    for target in batch
                ]
                for idx, (target, future) in enumerate(zip(batch, futures, strict=True), start=offset + 1):
                    product_id, variant_id, _, _ = target
                    generated_card, locales = future.result()
                    _store_generated_card(
                        session,
                        job_id=job_id,
                        card_run=card_run,
                        created_cards=created_cards,
                        generated_card=generated_card,
                        locales=locales,
                        product_id=product_id,
                        variant_id=variant_id,
                        ambiguities_by_product=ambiguities_by_product,
                        seen_ambiguity_keys=seen_ambiguity_keys,
                        provider=provider,
                        idx=idx,
                        total_cards=total_cards,
                        commit_progress=commit_progress,
                    )
    except (OperationPausedError, OperationStoppedError, OperationCancelledError) as error:
        _finish_stage_on_control_error(
            session,
            card_run=card_run,
            created_cards=created_cards,
            total_cards=total_cards,
            error=error,
            commit_progress=commit_progress,
        )
        raise


def generate_cards_for_job(
    session: Session,
    settings: Settings,
    *,
    job: ProcessingJob,
    document_id: UUID,
    input_fp: str,
    max_cards: int,
    commit_progress: bool,
) -> int:
    """Выполняет этап `card_content`: генерирует карточки и обновляет статус ревью задачи."""
    job_id = job.id
    # Блокируем строку job, чтобы pause/resume не стартовал второй card_content параллельно.
    session.refresh(job, with_for_update=True)
    existing_running = session.execute(
        select(ProcessingStageRun)
        .where(
            ProcessingStageRun.processing_job_id == job_id,
            ProcessingStageRun.stage_name == "card_content",
            ProcessingStageRun.status == StageRunStatus.RUNNING.value,
        )
        .limit(1)
    ).scalar_one_or_none()
    if existing_running is not None and is_stale_stage_run(existing_running):
        # Воркер потерян (например, `SoftTimeLimitExceeded` без закрытия этапа) —
        # закрываем его, чтобы дописать оставшиеся карточки, а не глотать чекпоинт.
        finish_stage(existing_running, status=StageRunStatus.FAILED, error="WORKER_LOST")
        session.flush()
        existing_running = None
    if existing_running is not None:
        logger.warning(
            "card_generation_skipped_already_running",
            job_id=str(job_id),
            stage_run_id=str(existing_running.id),
        )
        checkpoint = existing_running.checkpoint if isinstance(existing_running.checkpoint, dict) else {}
        return int(checkpoint.get("cards") or 0)
    card_run = start_stage(
        session,
        job_id=job_id,
        document_id=document_id,
        stage_name="card_content",
        input_fp=input_fp,
    )
    # AI-resume / pause раньше мог оставить PROCESSING — UI тогда рисует этап 1.
    if job.workflow_status in {
        WorkflowStatus.PROCESSING.value,
        WorkflowStatus.MATCHING.value,
    }:
        job.workflow_status = WorkflowStatus.GENERATING_CARDS.value
    # Сразу публикуем RUNNING, чтобы параллельный resume увидел занятость до LLM.
    commit_if_enabled(session, commit_progress)
    profile = resolve_content_profile_for_settings(settings)
    deterministic = (job.settings_snapshot or {}).get("card_generation_mode") == "deterministic"
    provider = None if deterministic else build_text_provider(settings)
    job_instructions = job.task_instructions

    card_targets = collect_card_targets(session, job_id=job_id, max_cards=max_cards)
    media_by_product = _load_primary_media(session, card_targets)
    total_cards = len(card_targets)
    prepared_targets = [
        (
            product_row.id,
            variant.id if variant else None,
            facts,
            choose_primary_media_id(media_by_product.get(product_row.id, [])),
        )
        for product_row, variant, facts in card_targets
    ]
    logger.info(
        "card_generation_started",
        job_id=str(job_id),
        generator="openrouter" if provider is not None else "deterministic_fallback",
        targets_count=total_cards,
    )
    card_run.checkpoint = _stage_checkpoints(0, total_cards)
    commit_if_enabled(session, commit_progress)

    target_locale = _target_locale(job, settings, profile)
    ambiguities_by_product: dict[UUID, list[dict[str, Any]]] = {
        product_row.id: _extract_product_ambiguities(product_row, variant) for product_row, variant, _ in card_targets
    }
    seen_ambiguity_keys: set[tuple[str, str, str]] = set()
    created_cards: list[ProductCard] = []
    _run_generation_loop(
        session,
        settings,
        job=job,
        job_id=job_id,
        card_run=card_run,
        prepared_targets=prepared_targets,
        total_cards=total_cards,
        profile=profile,
        deterministic=deterministic,
        provider=provider,
        job_instructions=job_instructions,
        target_locale=target_locale,
        ambiguities_by_product=ambiguities_by_product,
        seen_ambiguity_keys=seen_ambiguity_keys,
        created_cards=created_cards,
        commit_progress=commit_progress,
    )

    cards_count = len(created_cards)
    session.refresh(job, attribute_names=["workflow_status"])
    refresh_job_review_status(session, job_id)
    finish_stage(
        card_run,
        status=StageRunStatus.SUCCEEDED,
        checkpoint=_stage_checkpoints(total_cards, total_cards),
    )
    logger.info("card_generation_completed", job_id=str(job_id), cards_created=cards_count)
    return cards_count
