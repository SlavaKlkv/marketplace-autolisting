"""Обновление фактов и адресная регенерация полей карточки."""

from __future__ import annotations

from collections.abc import Sequence
import copy
from typing import Any
from uuid import UUID

from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from app.agents.card_content import GENERATED_TEXT_FIELDS, CardContentAgent, ProviderCardGenerator
from app.agents.contracts import CardContentInput
from app.domain.card_fingerprint import card_fingerprint
from app.models import ProcessingJob, ProductCard
from app.providers.fx import SnapshotExchangeRates
from app.services.card_versioning.errors import business_error
from app.services.card_versioning.queries import assert_expected, current_locales, get_latest_card, list_locales
from app.services.card_versioning.types import VersionResult
from app.services.card_versioning.versions import add_locales, spawn_version
from app.services.content_profile import ContentProfileContract, default_content_profile
from app.services.localization import (
    ProviderTextTranslator,
    TextTranslator,
    build_locales,
    translate_pending_locale_fields,
)


def merge_task_instructions(*parts: str | None) -> str | None:
    """Склеивает непустые инструкции задачи и пользователя в один текст."""
    merged = "\n".join(part.strip() for part in parts if part and part.strip())
    return merged or None


def fact_origins_from_payload(payload: dict[str, Any]) -> dict[str, str]:
    """Извлекает origins подтверждённых атрибутов из payload."""
    origins = payload.get("field_origins") or {}
    return {key.removeprefix("attributes."): value for key, value in origins.items() if key.startswith("attributes.")}


def _merge_target_locale(
    prev: dict[str, Any] | None,
    target_new: dict[str, Any],
    regen_set: set[str] | None,
) -> dict[str, Any]:
    """Обновляет в целевой локали только перегенерированные поля, сохраняя остальные."""
    if prev is None:
        return copy.deepcopy(target_new)
    combined = copy.deepcopy(prev)
    combined_fields: dict[str, Any] = copy.deepcopy(combined.get("fields") or {})
    new_fields: dict[str, Any] = target_new.get("fields") or {}
    if regen_set is None or "title" in regen_set:
        combined["title"] = target_new.get("title")
    if regen_set is None or "description" in regen_set:
        combined["description"] = target_new.get("description")
    if (regen_set is None or "bullets" in regen_set) and "bullets" in new_fields:
        combined_fields["bullets"] = copy.deepcopy(new_fields["bullets"])
    if (regen_set is None or "short_description" in regen_set) and "short_description" in new_fields:
        combined_fields["short_description"] = copy.deepcopy(new_fields["short_description"])
    raw_pending = combined_fields.get("pending_translations")
    if isinstance(raw_pending, dict):
        kept_pending = {
            k: copy.deepcopy(v) for k, v in raw_pending.items() if regen_set is not None and k not in regen_set
        }
        if kept_pending:
            combined_fields["pending_translations"] = kept_pending
        else:
            combined_fields.pop("pending_translations", None)
    combined["fields"] = combined_fields
    return combined


def _pending_for_other_locale(
    target_new: dict[str, Any],
    prev_target: dict[str, Any] | None,
    regen_set: set[str] | None,
    *,
    target_locale: str,
) -> dict[str, Any]:
    """Новые pending-переводы title/description для незатронутой локали."""
    pending: dict[str, Any] = {}
    for key in ("title", "description"):
        if regen_set is not None and key not in regen_set:
            continue
        new_text = target_new.get(key)
        prev_text = prev_target.get(key) if prev_target is not None else None
        if isinstance(new_text, str) and new_text.strip() and new_text != prev_text:
            pending[key] = {"text": new_text, "source_locale": target_locale}
    return pending


def _merge_for_target_locale(
    old: list[dict[str, Any]],
    new_by_locale: dict[str, dict[str, Any]],
    *,
    regen_set: set[str] | None,
    target_locale: str,
) -> list[dict[str, Any]]:
    """Слияние локалей при адресной регенерации конкретной локали."""
    target_new = new_by_locale.get(target_locale)
    prev_target = next((item for item in old if item["locale"] == target_locale), None)
    merged: list[dict[str, Any]] = []
    seen_target = False
    for prev_item in old:
        loc = prev_item["locale"]
        if loc == target_locale:
            seen_target = True
            if target_new is not None:
                merged.append(_merge_target_locale(prev_item, target_new, regen_set))
            else:
                merged.append(copy.deepcopy(prev_item))
            continue
        other = copy.deepcopy(prev_item)
        other_fields: dict[str, Any] = other.get("fields") or {}
        if target_new is not None and not other_fields.get("user_edited"):
            existing = other_fields.get("pending_translations")
            pending: dict[str, Any] = dict(existing) if isinstance(existing, dict) else {}
            pending.update(_pending_for_other_locale(target_new, prev_target, regen_set, target_locale=target_locale))
            if pending:
                other_fields["pending_translations"] = pending
            other["fields"] = other_fields
        merged.append(other)
    if not seen_target and target_new is not None:
        merged.append(copy.deepcopy(target_new))
    return merged


def _merge_regenerated_locale(item: dict[str, Any], prev: dict[str, Any], regen_set: set[str]) -> dict[str, Any]:
    """Сохраняет нетронутые (вне `regen_set`) поля предыдущей локали в новой."""
    combined = copy.deepcopy(item)
    if "title" not in regen_set and prev.get("title") is not None:
        combined["title"] = prev["title"]
    if "description" not in regen_set and prev.get("description") is not None:
        combined["description"] = prev["description"]
    prev_fields = prev.get("fields") or {}
    for field in ("bullets", "short_description"):
        if field not in regen_set and field in prev_fields:
            combined["fields"] = {**combined["fields"], field: copy.deepcopy(prev_fields[field])}
    prev_pending = prev_fields.get("pending_translations")
    if isinstance(prev_pending, dict):
        kept_pending = {k: copy.deepcopy(v) for k, v in prev_pending.items() if k not in regen_set}
        if kept_pending:
            combined["fields"] = {**combined["fields"], "pending_translations": kept_pending}
    return combined


def _merge_all_locales(
    old_by_locale: dict[str, dict[str, Any]],
    new: list[dict[str, Any]],
    *,
    regen_set: set[str] | None,
) -> list[dict[str, Any]]:
    """Слияние локалей по всем целевым локалям без адресного target_locale."""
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
        merged.append(_merge_regenerated_locale(item, prev, regen_set))
    return merged


def merge_locales(
    old: list[dict[str, Any]],
    new: list[dict[str, Any]],
    *,
    regenerated_fields: Sequence[str] | None = None,
    target_locale: str | None = None,
) -> list[dict[str, Any]]:
    """Сохраняет правки локалей пользователем и нетронутые поля при адресной регенерации."""
    old_by_locale = {item["locale"]: item for item in old}
    regen_set = set(regenerated_fields) if regenerated_fields is not None else None
    if target_locale is not None:
        new_by_locale = {item["locale"]: item for item in new}
        return _merge_for_target_locale(old, new_by_locale, regen_set=regen_set, target_locale=target_locale)
    return _merge_all_locales(old_by_locale, new, regen_set=regen_set)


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
    target_locale: str | None = None,
) -> VersionResult:
    """Сохраняет результат агента как новую PENDING-версию, если fingerprint изменился."""
    payload = copy.deepcopy(new_payload)
    snapshot = SnapshotExchangeRates.load_latest(session, current.processing_job_id)
    regenerated_fields = (payload.get("generation") or {}).get("regenerated_fields")
    built_locales = build_locales(
        payload,
        profile=profile,
        translator=translator,
        snapshot=snapshot,
        target_locales=[target_locale] if target_locale is not None else None,
    )
    locales = merge_locales(
        current_locales(session, current),
        built_locales,
        regenerated_fields=regenerated_fields,
        target_locale=target_locale,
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
        target_locale=locale,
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
    """Лениво достраивает отсутствующую локаль или инкрементально допереводит новые изменения."""
    active_profile = profile or default_content_profile()
    if locale not in active_profile.config.locales:
        raise business_error("UNKNOWN_LOCALE", f"Неподдерживаемая локаль: {locale}", 422)
    card = get_latest_card(session, card_id)
    rows = list_locales(session, card)
    target_row = next((row for row in rows if row.locale == locale), None)
    active_translator = translator or (_translator_for_agent(agent) if agent is not None else None)
    if target_row is not None:
        fields = copy.deepcopy(target_row.fields) if isinstance(target_row.fields, dict) else {}
        pending = fields.get("pending_translations")
        if not isinstance(pending, dict) or not pending:
            return card
        translated = translate_pending_locale_fields(
            pending,
            target_locale=locale,
            translator=active_translator,
        )
        # Если переводчик недоступен или вернул ошибку, очередь остаётся: иначе текст навсегда
        # останется непереведённым (pending снимался даже без результата).
        if "title" in translated:
            target_row.title = translated["title"]
        if "description" in translated:
            target_row.description = translated["description"]
        if "category_path" in translated:
            fields["category_path"] = translated["category_path"]
        suggestion_updates = {
            key.removeprefix("category_suggestion:"): value
            for key, value in translated.items()
            if key.startswith("category_suggestion:") and value
        }
        if suggestion_updates:
            raw_localized = fields.get("category_suggestions")
            localized_suggestions: dict[str, Any] = dict(raw_localized) if isinstance(raw_localized, dict) else {}
            localized_suggestions.update(suggestion_updates)
            fields["category_suggestions"] = localized_suggestions
        attr_updates = {
            key.removeprefix("attr:"): value for key, value in translated.items() if key.startswith("attr:") and value
        }
        if attr_updates:
            raw_loc_attrs = fields.get("attributes")
            loc_attrs: dict[str, Any] = dict(raw_loc_attrs) if isinstance(raw_loc_attrs, dict) else {}
            loc_attrs.update(attr_updates)
            fields["attributes"] = loc_attrs
        remaining_pending = {key: value for key, value in pending.items() if key not in translated}
        if remaining_pending:
            fields["pending_translations"] = remaining_pending
        else:
            fields.pop("pending_translations", None)
        target_row.fields = fields
        flag_modified(target_row, "fields")
        session.flush()
        return card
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
