"""Обновление фактов и адресная регенерация полей карточки."""

from __future__ import annotations

from collections.abc import Sequence
import copy
from typing import Any
from uuid import UUID

from sqlalchemy.orm import Session

from app.agents.card_content import GENERATED_TEXT_FIELDS, CardContentAgent, ProviderCardGenerator
from app.agents.contracts import CardContentInput
from app.domain.card_fingerprint import card_fingerprint
from app.models import ProcessingJob, ProductCard
from app.providers.fx import SnapshotExchangeRates
from app.services.card_versioning.errors import business_error
from app.services.card_versioning.queries import assert_expected, current_locales, get_latest_card
from app.services.card_versioning.types import VersionResult
from app.services.card_versioning.versions import add_locales, spawn_version
from app.services.content_profile import ContentProfileContract, default_content_profile
from app.services.localization import ProviderTextTranslator, TextTranslator, build_locales


def merge_task_instructions(*parts: str | None) -> str | None:
    """Склеивает непустые инструкции задачи и пользователя в один текст."""
    merged = "\n".join(part.strip() for part in parts if part and part.strip())
    return merged or None


def fact_origins_from_payload(payload: dict[str, Any]) -> dict[str, str]:
    """Извлекает origins подтверждённых атрибутов из payload."""
    origins = payload.get("field_origins") or {}
    return {key.removeprefix("attributes."): value for key, value in origins.items() if key.startswith("attributes.")}


def merge_locales(
    old: list[dict[str, Any]],
    new: list[dict[str, Any]],
    *,
    regenerated_fields: Sequence[str] | None = None,
) -> list[dict[str, Any]]:
    """Сохраняет правки локалей пользователем и нетронутые поля при адресной регенерации."""
    old_by_locale = {item["locale"]: item for item in old}
    regen_set = set(regenerated_fields) if regenerated_fields is not None else None
    merged: list[dict[str, Any]] = []
    for item in new:
        prev = old_by_locale.get(item["locale"])
        if prev is None:
            merged.append(item)
            continue
        if prev["fields"].get("user_edited"):
            merged.append(prev)
            continue
        if regen_set is None:
            merged.append(item)
            continue
        combined = copy.deepcopy(item)
        if "title" not in regen_set and prev.get("title") is not None:
            combined["title"] = prev["title"]
        if "description" not in regen_set and prev.get("description") is not None:
            combined["description"] = prev["description"]
        prev_fields = prev.get("fields") or {}
        if "bullets" not in regen_set and "bullets" in prev_fields:
            combined["fields"] = {**combined["fields"], "bullets": copy.deepcopy(prev_fields["bullets"])}
        if "short_description" not in regen_set and "short_description" in prev_fields:
            combined["fields"] = {
                **combined["fields"],
                "short_description": copy.deepcopy(prev_fields["short_description"]),
            }
        merged.append(combined)
    return merged


def _translator_for_agent(agent: CardContentAgent) -> ProviderTextTranslator | None:
    """Возвращает переводчик поверх провайдера, если агент использует LLM-генератор."""
    generator = getattr(agent, "_generator", None)
    if isinstance(generator, ProviderCardGenerator):
        return ProviderTextTranslator(generator.provider)
    return None


def spawn_regenerated(
    session: Session,
    current: ProductCard,
    new_payload: dict[str, Any],
    profile: ContentProfileContract,
    actor: str | None,
    change_source: str,
    changed: list[str],
    translator: TextTranslator | None = None,
) -> VersionResult:
    """Сохраняет результат агента как новую PENDING-версию, если fingerprint изменился."""
    payload = copy.deepcopy(new_payload)
    snapshot = SnapshotExchangeRates.load_latest(session, current.processing_job_id)
    regenerated_fields = (payload.get("generation") or {}).get("regenerated_fields")
    locales = merge_locales(
        current_locales(session, current),
        build_locales(payload, profile=profile, translator=translator, snapshot=snapshot),
        regenerated_fields=regenerated_fields,
    )
    if card_fingerprint(payload, locales) == current.fingerprint:
        return VersionResult(current, created=False)
    new = spawn_version(
        session,
        current,
        payload=payload,
        locales=locales,
        change_source=change_source,
        change_payload={
            "actor": actor,
            "changed": changed,
            "regenerated_fields": (payload.get("generation") or {}).get("regenerated_fields", []),
        },
    )
    return VersionResult(new, created=True)


def _job_instructions(session: Session, job_id: UUID) -> str | None:
    """Возвращает инструкции задачи обработки, если задача существует."""
    job = session.get(ProcessingJob, job_id)
    return job.task_instructions if job is not None else None


def update_facts_for_card(
    session: Session,
    current: ProductCard,
    facts_patch: dict[str, Any],
    *,
    fact_origins: dict[str, str] | None = None,
    agent: CardContentAgent | None = None,
    actor: str | None = None,
    change_source: str = "FACTS_UPDATE",
    profile: ContentProfileContract | None = None,
) -> VersionResult:
    """Обновляет факты на уже загруженной карточке (без повторного get_latest / assert)."""
    active_agent = agent or CardContentAgent(profile=profile)
    facts = {**(current.payload.get("facts") or {}), **facts_patch}
    origins_in = {**fact_origins_from_payload(current.payload), **(fact_origins or {})}
    result = active_agent.run(
        CardContentInput(
            processing_job_id=current.processing_job_id,
            product_id=current.product_id or current.card_id,
            variant_id=current.variant_id,
            confirmed_facts=facts,
            fact_origins=origins_in,
            task_instructions=_job_instructions(session, current.processing_job_id),
        ),
        previous=current.payload,
        card_id=current.card_id,
        version=current.version + 1,
    )
    return spawn_regenerated(
        session,
        current,
        result.card.payload,
        active_agent.profile,
        actor,
        change_source,
        sorted(facts_patch),
        translator=_translator_for_agent(active_agent),
    )


def update_facts(
    session: Session,
    card_id: UUID,
    facts_patch: dict[str, Any],
    *,
    fact_origins: dict[str, str] | None = None,
    agent: CardContentAgent | None = None,
    expected_version: int | None = None,
    expected_fingerprint: str | None = None,
    actor: str | None = None,
    change_source: str = "FACTS_UPDATE",
    profile: ContentProfileContract | None = None,
) -> VersionResult:
    """Обновляет подтверждённые факты и инкрементально перегенерирует затронутые поля → новая PENDING-версия."""
    current = get_latest_card(session, card_id)
    assert_expected(current, expected_version, expected_fingerprint)
    return update_facts_for_card(
        session,
        current,
        facts_patch,
        fact_origins=fact_origins,
        agent=agent,
        actor=actor,
        change_source=change_source,
        profile=profile,
    )


def regenerate_fields(
    session: Session,
    card_id: UUID,
    fields: list[str],
    *,
    agent: CardContentAgent | None = None,
    locale: str = "ru",
    expected_version: int | None = None,
    expected_fingerprint: str | None = None,
    actor: str | None = None,
    task_instructions: str | None = None,
    change_source: str = "REGENERATION",
) -> VersionResult:
    """Адресная перегенерация выбранных полей из подтверждённых фактов."""
    current = get_latest_card(session, card_id)
    assert_expected(current, expected_version, expected_fingerprint)
    active_agent = agent or CardContentAgent()
    instructions = (
        task_instructions if task_instructions is not None else _job_instructions(session, current.processing_job_id)
    )
    result = active_agent.run(
        CardContentInput(
            processing_job_id=current.processing_job_id,
            product_id=current.product_id or current.card_id,
            variant_id=current.variant_id,
            confirmed_facts=dict(current.payload.get("facts") or {}),
            fact_origins=fact_origins_from_payload(current.payload),
            task_instructions=instructions,
        ),
        locale=locale,
        previous=current.payload,
        fields=fields,
        card_id=current.card_id,
        version=current.version + 1,
    )
    return spawn_regenerated(
        session,
        current,
        result.card.payload,
        active_agent.profile,
        actor,
        change_source,
        fields,
        translator=_translator_for_agent(active_agent),
    )


def apply_user_request(
    session: Session,
    card_id: UUID,
    text: str,
    *,
    target_field: str | None = None,
    agent: CardContentAgent | None = None,
    locale: str = "ru",
    actor: str | None = None,
) -> VersionResult:
    """Применяет свободный запрос пользователя: перегенерация полей с учётом текста правки."""
    fields = [target_field] if target_field in GENERATED_TEXT_FIELDS else list(GENERATED_TEXT_FIELDS)
    current = get_latest_card(session, card_id)
    merged = merge_task_instructions(_job_instructions(session, current.processing_job_id), text)
    return regenerate_fields(
        session,
        card_id,
        fields,
        agent=agent,
        locale=locale,
        actor=actor,
        task_instructions=merged,
        change_source="USER_REQUEST",
    )


def ensure_card_locale(
    session: Session,
    card_id: UUID,
    locale: str,
    *,
    profile: ContentProfileContract | None = None,
    agent: CardContentAgent | None = None,
    translator: TextTranslator | None = None,
) -> ProductCard:
    """Лениво достраивает и кеширует в БД недостающую локаль актуальной версии карточки."""
    active_profile = profile or default_content_profile()
    if locale not in active_profile.config.locales:
        raise business_error("UNKNOWN_LOCALE", f"Неподдерживаемая локаль: {locale}", 422)
    card = get_latest_card(session, card_id)
    existing = current_locales(session, card)
    if any(item["locale"] == locale for item in existing):
        return card
    active_translator = translator or (_translator_for_agent(agent) if agent is not None else None)
    snapshot = SnapshotExchangeRates.load_latest(session, card.processing_job_id)
    built = build_locales(
        card.payload,
        profile=active_profile,
        translator=active_translator,
        snapshot=snapshot,
        target_locales=[locale],
    )
    add_locales(session, card, built)
    session.flush()
    return card
