"""Версионирование: правка карточки/курса → новая PENDING-версия; устаревшее подтверждение блокируется."""

from __future__ import annotations

from collections.abc import Callable
from decimal import Decimal
from typing import Any
from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.card_content import CardContentAgent
from app.errors import AppError
from app.models import (
    FieldEvidence,
    FieldReviewDecision,
    FieldReviewItem,
    ProcessingJob,
    ProductCard,
    ProductCardChange,
    ProductCardReview,
)
from app.providers.fx import SnapshotExchangeRates
from app.schemas.enums import ApprovalStatus
from app.services import card_versioning as cv
from app.services.localization import required_fx_pairs
from tests.unit.stage5.conftest import FACTS, load_profile


def _approve(session: Session, card: ProductCard) -> ProductCard:
    result = cv.decide_card(
        session, card.card_id, decision=ApprovalStatus.APPROVED, version=card.version, fingerprint=card.fingerprint
    )
    session.commit()
    return result


def test_create_card_is_pending_v1_with_locales(session: Session, make_card: Callable[..., ProductCard]) -> None:
    card = make_card()
    assert (card.version, card.approval_status, card.is_latest) == (1, "PENDING", True)
    assert len(card.fingerprint) == 64
    assert {row.locale for row in cv.list_locales(session, card)} == {"ru", "en", "zh-CN"}
    assert card.category_code == "HOME.FURNITURE"
    change = session.execute(select(ProductCardChange)).scalar_one()
    assert (change.from_version, change.to_version, change.change_source) == (None, 1, "GENERATION")


def test_any_card_edit_creates_new_pending_version(session: Session, make_card: Callable[..., ProductCard]) -> None:
    v1 = make_card()
    approved = _approve(session, v1)
    assert approved.approval_status == "APPROVED"
    result = cv.edit_card(session, v1.card_id, field_edits={"title": "Новый заголовок"}, actor="tg:1")
    session.commit()
    assert result.created
    v2 = result.card
    assert (v2.version, v2.approval_status, v2.is_latest) == (2, "PENDING", True)
    assert v2.fingerprint != v1.fingerprint
    session.refresh(v1)
    assert v1.is_latest is False
    assert v2.payload["fields"]["title"] == "Новый заголовок"
    assert v2.payload["field_origins"]["title"] == "USER_INPUT"
    change = session.execute(select(ProductCardChange).where(ProductCardChange.to_version == 2)).scalar_one()
    assert change.from_fingerprint == v1.fingerprint and change.change_payload["actor"] == "tg:1"


def test_stale_approval_is_blocked_after_edit(session: Session, make_card: Callable[..., ProductCard]) -> None:
    v1 = make_card()
    old_fingerprint = v1.fingerprint
    _approve(session, v1)
    cv.edit_card(session, v1.card_id, field_edits={"description": "Другое описание"})
    session.commit()
    # Подтверждение прежней версии/fingerprint блокируется
    with pytest.raises(AppError) as stale:
        cv.decide_card(session, v1.card_id, decision=ApprovalStatus.APPROVED, version=1, fingerprint=old_fingerprint)
    assert (stale.value.code, stale.value.http_status) == ("STALE_APPROVAL", 409)
    # Версия верная, fingerprint устарел — тоже блокируется
    with pytest.raises(AppError):
        cv.decide_card(session, v1.card_id, decision=ApprovalStatus.APPROVED, version=2, fingerprint=old_fingerprint)
    # Проверка при использовании (экспорт/публикация): актуальная версия ещё не подтверждена
    with pytest.raises(AppError) as unusable:
        cv.assert_approval_current(session, v1.card_id)
    assert unusable.value.code == "STALE_APPROVAL"
    latest = cv.get_latest_card(session, v1.card_id)
    cv.decide_card(
        session, v1.card_id, decision=ApprovalStatus.APPROVED, version=latest.version, fingerprint=latest.fingerprint
    )
    assert cv.assert_approval_current(session, v1.card_id).version == 2


def test_assert_approval_current_requires_matching_review(
    session: Session, make_card: Callable[..., ProductCard]
) -> None:
    card = make_card()
    card.approval_status = "APPROVED"  # статус без записи review — невалидное подтверждение
    session.commit()
    with pytest.raises(AppError):
        cv.assert_approval_current(session, card.card_id)


def test_edit_with_stale_expected_version_is_blocked(session: Session, make_card: Callable[..., ProductCard]) -> None:
    v1 = make_card()
    cv.edit_card(session, v1.card_id, field_edits={"title": "A"})
    with pytest.raises(AppError) as by_version:
        cv.edit_card(session, v1.card_id, field_edits={"title": "B"}, expected_version=1)
    with pytest.raises(AppError) as by_fingerprint:
        cv.edit_card(session, v1.card_id, field_edits={"title": "B"}, expected_fingerprint=v1.fingerprint)
    assert by_version.value.code == by_fingerprint.value.code == "STALE_APPROVAL"


def test_noop_edit_does_not_create_version(session: Session, make_card: Callable[..., ProductCard]) -> None:
    card = make_card()
    # Значение совпало с baseline — происхождение не меняется, новая версия не создаётся.
    noop = cv.edit_card(session, card.card_id, field_edits={"title": card.payload["fields"]["title"]})
    assert not noop.created and noop.card.version == 1
    # Реальная правка создаёт версию, а повторная отправка того же значения — нет.
    edited = cv.edit_card(session, card.card_id, field_edits={"title": "Другой заголовок"})
    assert edited.created and edited.card.version == 2
    again = cv.edit_card(session, card.card_id, field_edits={"title": "Другой заголовок"})
    assert not again.created and again.card.version == 2


def test_edit_validations(session: Session, make_card: Callable[..., ProductCard]) -> None:
    card = make_card()
    with pytest.raises(AppError) as unknown:
        cv.edit_card(session, card.card_id, field_edits={"gtin": "1"})
    assert unknown.value.code == "UNKNOWN_FIELD"
    with pytest.raises(AppError) as price:
        cv.edit_card(session, card.card_id, price={"amount": "abc", "currency": "RUB"})
    assert price.value.code == "INVALID_PRICE"
    with pytest.raises(AppError) as locale:
        cv.edit_card(session, card.card_id, locale_edits={"de": {"title": "x"}})
    assert locale.value.code == "UNKNOWN_LOCALE"
    with pytest.raises(AppError) as missing:
        cv.get_latest_card(session, uuid4())
    assert missing.value.http_status == 404
    with pytest.raises(AppError):
        cv.get_card_version(session, card.card_id, 99)


def test_edit_price_category_media_attributes_and_locale(
    session: Session, make_card: Callable[..., ProductCard]
) -> None:
    card = make_card()
    result = cv.edit_card(
        session,
        card.card_id,
        field_edits={"attributes": {"color": "белый"}, "bullets": ["Свой пункт"]},
        price={"amount": "999,90", "currency": "usd"},
        category={"code": "MANUAL", "path": "Вручную"},
        media={"primary": "m1", "excluded": ["m2"]},
        locale_edits={"en": {"title": "Edited EN", "description": "Edited desc"}},
    )
    new = result.card
    assert new.payload["price"] == {"amount": "999.90", "currency": "USD"}
    assert new.payload["fields"]["attributes"]["color"] == "белый"
    assert new.payload["field_origins"]["attributes.color"] == "USER_INPUT"
    assert (new.category_code, new.category_path) == ("MANUAL", "Вручную")
    assert new.payload["media"] == {"primary": "m1", "excluded": ["m2"]}
    en = next(row for row in cv.list_locales(session, new) if row.locale == "en")
    assert (en.title, en.fields["user_edited"]) == ("Edited EN", True)
    assert en.fields["price_display"]["original"] == {"amount": "999.90", "currency": "USD"}


def test_fx_change_creates_new_pending_version(
    session: Session, job: ProcessingJob, make_card: Callable[..., ProductCard]
) -> None:
    first = SnapshotExchangeRates(job.id, {("RUB", "USD"): Decimal("0.011"), ("RUB", "CNY"): Decimal("0.08")})
    card = make_card(snapshot=first)
    _approve(session, card)
    assert required_fx_pairs("RUB") == [("RUB", "CNY"), ("RUB", "USD")]
    # Повторное применение того же снимка версию не создаёт, но первый раз курс попадает в payload
    initial = cv.apply_fx_snapshot(session, card.card_id, first)
    session.commit()
    assert initial.created and initial.card.payload["fx"]["snapshot_fingerprint"] == first.fingerprint
    assert not cv.apply_fx_snapshot(session, card.card_id, first).created
    second = SnapshotExchangeRates(job.id, {("RUB", "USD"): Decimal("0.012"), ("RUB", "CNY"): Decimal("0.08")})
    changed = cv.apply_fx_snapshot(session, card.card_id, second, actor="fx")
    session.commit()
    assert changed.created
    assert changed.card.approval_status == "PENDING"
    assert changed.card.version == initial.card.version + 1
    en = next(row for row in cv.list_locales(session, changed.card) if row.locale == "en")
    assert en.fields["price_display"]["converted"] == {
        "amount": "14.41",
        "currency": "USD",
        "rate": "0.012",
        "snapshot_fingerprint": second.fingerprint,
    }
    change = session.execute(
        select(ProductCardChange).where(ProductCardChange.to_version == changed.card.version)
    ).scalar_one()
    assert change.change_source == "FX_CHANGE"
    assert change.change_payload["from_snapshot"] == first.fingerprint
    with pytest.raises(AppError):  # подтверждение до смены курса устарело
        cv.decide_card(
            session, card.card_id, decision=ApprovalStatus.APPROVED, version=card.version, fingerprint=card.fingerprint
        )


def test_apply_fx_snapshot_to_job_covers_all_cards(
    session: Session, job: ProcessingJob, make_card: Callable[..., ProductCard]
) -> None:
    make_card()
    make_card({**FACTS, "title": "Стол офисный", "model_code": "T-1"})
    snapshot = SnapshotExchangeRates(job.id, {("RUB", "USD"): Decimal("0.011"), ("RUB", "CNY"): Decimal("0.08")})
    results = cv.apply_fx_snapshot_to_job(session, job.id, snapshot)
    assert [r.created for r in results] == [True, True]


def test_regenerate_fields_creates_version_and_keeps_user_locale_edits(
    session: Session, make_card: Callable[..., ProductCard]
) -> None:
    card = make_card()
    agent = CardContentAgent(load_profile())
    cv.edit_card(session, card.card_id, locale_edits={"zh-CN": {"title": "自定义标题"}})
    result = cv.regenerate_fields(session, card.card_id, ["description"], agent=agent, expected_version=2)
    # Описание уже соответствует шаблону → fingerprint тот же, версия не создаётся
    assert not result.created
    forced = cv.update_facts(session, card.card_id, {"material": "ткань"}, agent=agent, actor="u")
    assert forced.created and forced.card.payload["facts"]["material"] == "ткань"
    zh = next(row for row in cv.list_locales(session, forced.card) if row.locale == "zh-CN")
    assert zh.title == "自定义标题"
    assert forced.card.payload["generation"]["regenerated_fields"] == ["short_description", "description", "bullets"]
    changed = cv.regenerate_fields(session, card.card_id, ["title"], agent=agent, locale="en")
    assert not changed.created or changed.card.version >= 4


def _candidate(
    session: Session, card: ProductCard, field: str, value: str | None, *, source_type: str = "EXTERNAL_WEB"
) -> FieldReviewItem:
    evidence = FieldEvidence(
        processing_job_id=card.processing_job_id,
        target_field=field,
        association_status="CANDIDATE",
        source_type=source_type,
        raw_value=value,
        publisher_domain="example.com",
    )
    session.add(evidence)
    session.flush()
    item = FieldReviewItem(
        processing_job_id=card.processing_job_id,
        product_card_id=card.id,
        evidence_id=evidence.id,
        target_field=field,
        candidate_value=value,
        reason="enrichment",
    )
    session.add(item)
    session.commit()
    return item


def test_field_review_accept_creates_new_pending_version(
    session: Session, make_card: Callable[..., ProductCard]
) -> None:
    card = make_card()
    item = _candidate(session, card, "weight", "12 кг")
    _approve(session, card)
    done, new_card = cv.decide_field_review(
        session, item.id, decision="ACCEPT", version=1, fingerprint=card.fingerprint, decided_by="tg:7"
    )
    session.commit()
    assert done.status == "ACCEPTED"
    assert new_card.version == 2 and new_card.approval_status == "PENDING"
    assert new_card.payload["facts"]["weight"] == "12 кг"
    assert new_card.payload["field_origins"]["attributes.weight"] == "EXTERNAL_WEB"
    decision = session.execute(select(FieldReviewDecision)).scalar_one()
    assert (decision.decision, decision.version, decision.fingerprint) == ("ACCEPT", 1, card.fingerprint)
    evidence = session.get(FieldEvidence, item.evidence_id)
    assert evidence is not None and evidence.association_status == "CONFIRMED"
    with pytest.raises(AppError) as again:
        cv.decide_field_review(session, item.id, decision="ACCEPT", version=2, fingerprint=new_card.fingerprint)
    assert again.value.code == "FIELD_REVIEW_ALREADY_DECIDED"


def test_field_review_reject_and_validation(session: Session, make_card: Callable[..., ProductCard]) -> None:
    card = make_card()
    item = _candidate(session, card, "weight", "12 кг")
    with pytest.raises(AppError) as stale:
        cv.decide_field_review(session, item.id, decision="REJECT", version=1, fingerprint="x" * 64)
    assert stale.value.code == "STALE_APPROVAL"
    with pytest.raises(AppError) as invalid:
        cv.decide_field_review(session, item.id, decision="MAYBE", version=1, fingerprint=card.fingerprint)
    assert invalid.value.code == "INVALID_DECISION"
    with pytest.raises(AppError) as missing:
        cv.decide_field_review(session, uuid4(), decision="REJECT", version=1, fingerprint=card.fingerprint)
    assert missing.value.http_status == 404
    rejected, same = cv.decide_field_review(
        session, item.id, decision="REJECT", version=1, fingerprint=card.fingerprint
    )
    assert rejected.status == "REJECTED" and same.version == 1
    evidence = session.get(FieldEvidence, item.evidence_id)
    assert evidence is not None and evidence.association_status == "REJECTED"
    orphan = FieldReviewItem(processing_job_id=card.processing_job_id, target_field="x", candidate_value="1")
    session.add(orphan)
    session.commit()
    with pytest.raises(AppError) as no_card:
        cv.decide_field_review(session, orphan.id, decision="ACCEPT", version=1, fingerprint=card.fingerprint)
    assert no_card.value.code == "FIELD_REVIEW_NO_CARD"
    empty = _candidate(session, card, "price", None)
    with pytest.raises(AppError) as no_value:
        cv.decide_field_review(session, empty.id, decision="ACCEPT", version=1, fingerprint=card.fingerprint)
    assert no_value.value.code == "FIELD_REVIEW_NO_CANDIDATE"


def test_accept_suitable_applies_only_non_conflicting_candidates_in_one_version(
    session: Session, make_card: Callable[..., ProductCard]
) -> None:
    card = make_card()
    ok_weight = _candidate(session, card, "weight", "12 кг")
    ok_warranty = _candidate(session, card, "warranty", "2 года")
    conflict = _candidate(session, card, "color", "красный")  # противоречит подтверждённому «чёрный»
    dup_a = _candidate(session, card, "gtin", "111")
    dup_b = _candidate(session, card, "gtin", "222")
    empty = _candidate(session, card, "material_x", None)
    items, new_card = cv.accept_suitable_candidates(
        session, card.card_id, version=1, fingerprint=card.fingerprint, decided_by="tg:1"
    )
    session.commit()
    assert {item.id for item in items} == {ok_weight.id, ok_warranty.id}
    assert new_card.version == 2 and new_card.approval_status == "PENDING"
    assert new_card.payload["facts"]["weight"] == "12 кг" and "gtin" not in new_card.payload["facts"]
    for untouched in (conflict, dup_a, dup_b, empty):
        session.refresh(untouched)
        assert untouched.status == "PENDING"
    nothing, same = cv.accept_suitable_candidates(session, card.card_id, version=2, fingerprint=new_card.fingerprint)
    assert nothing == [] and same.version == 2
    with pytest.raises(AppError):
        cv.accept_suitable_candidates(session, card.card_id, version=1, fingerprint=card.fingerprint)


def test_decide_card_reject_and_job_status(
    session: Session, job: ProcessingJob, make_card: Callable[..., ProductCard]
) -> None:
    first, second = make_card(), make_card({**FACTS, "model_code": "EC-200"})
    cv.decide_card(
        session, first.card_id, decision=ApprovalStatus.APPROVED, version=1, fingerprint=first.fingerprint, reviewer="r"
    )
    assert job.workflow_status == "PARTIALLY_APPROVED"
    cv.decide_card(session, second.card_id, decision=ApprovalStatus.APPROVED, version=1, fingerprint=second.fingerprint)
    assert job.workflow_status == "APPROVED"
    cv.edit_card(session, second.card_id, field_edits={"title": "Правка"})
    assert job.workflow_status == "PARTIALLY_APPROVED"
    latest = cv.get_latest_card(session, second.card_id)
    cv.decide_card(
        session,
        second.card_id,
        decision=ApprovalStatus.REJECTED,
        version=2,
        fingerprint=latest.fingerprint,
        comment="no",
    )
    review = session.execute(
        select(ProductCardReview).where(ProductCardReview.card_id == second.card_id, ProductCardReview.version == 2)
    ).scalar_one()
    assert review.approval_status == "REJECTED" and review.comment == "no"
    # Повторное решение той же версии обновляет review, а не нарушает уникальность
    cv.decide_card(session, second.card_id, decision=ApprovalStatus.APPROVED, version=2, fingerprint=latest.fingerprint)
    with pytest.raises(AppError) as invalid:
        cv.decide_card(
            session, second.card_id, decision=ApprovalStatus.PENDING, version=2, fingerprint=latest.fingerprint
        )
    assert invalid.value.code == "INVALID_DECISION"
    job.workflow_status = "PROCESSING"
    assert cv.refresh_job_review_status(session, job.id) is None
    assert cv.refresh_job_review_status(session, uuid4()) is None


def test_to_contract_roundtrip(session: Session, make_card: Callable[..., ProductCard]) -> None:
    card = make_card()
    contract = cv.to_contract(card)
    assert (contract.card_id, contract.version, contract.fingerprint) == (card.card_id, 1, card.fingerprint)
    assert load_profile().code == "default"


def test_regenerate_fields_forwards_job_task_instructions(
    session: Session, job: ProcessingJob, make_card: Callable[..., ProductCard]
) -> None:
    job.task_instructions = "выделить бренд"
    session.commit()
    card = make_card()
    seen: list[str | None] = []
    real_agent = CardContentAgent(load_profile())

    class _SpyGenerator:
        def generate(self, **kwargs: Any) -> dict[str, Any]:
            seen.append(kwargs.get("task_instructions"))
            return real_agent._fallback.generate(
                facts=kwargs["facts"],
                fields=kwargs["fields"],
                profile=kwargs["profile"],
                locale=kwargs["locale"],
                task_instructions=kwargs.get("task_instructions"),
            )

    spy_agent = CardContentAgent(load_profile(), generator=_SpyGenerator())
    cv.regenerate_fields(session, card.card_id, ["title"], agent=spy_agent)
    assert seen == ["выделить бренд"]


def test_regenerate_single_field_preserves_other_locale_fields(
    session: Session, make_card: Callable[..., ProductCard]
) -> None:
    """Адресная перегенерация одного поля не перезаписывает остальные поля в локалях."""
    card = make_card()
    # Имитируем ранее сгенерированный AI-заголовок в локалях (без user_edited).
    for row in cv.list_locales(session, card):
        if row.locale == "ru":
            row.title = "Сгенерированный ранее заголовок"
            row.fields = {**row.fields, "bullets": ["Старый буллит"]}
    session.flush()

    class _DescOnlyGenerator:
        def generate(self, **kwargs: Any) -> dict[str, Any]:
            facts = kwargs["facts"]
            return {"description": f"{facts.get('title', 'Товар')} — обновлённое описание из подтверждённых фактов."}

    agent = CardContentAgent(load_profile(), generator=_DescOnlyGenerator())
    result = cv.regenerate_fields(session, card.card_id, ["description"], agent=agent, locale="ru")
    assert result.created
    assert "обновлённое описание" in result.card.payload["fields"]["description"]
    ru_locale = next(row for row in cv.list_locales(session, result.card) if row.locale == "ru")
    assert ru_locale.title == "Сгенерированный ранее заголовок"
    assert ru_locale.fields.get("bullets") == ["Старый буллит"]


def test_edit_card_restores_previous_origin_when_reverted_to_baseline(
    session: Session, make_card: Callable[..., ProductCard]
) -> None:
    """Возврат поля к исходному значению (baseline) восстанавливает предыдущий field_origin."""
    card = make_card()
    original_title = card.payload["fields"]["title"]
    original_title_origin = card.payload["field_origins"]["title"]
    original_price = card.payload["price"]
    original_price_origin = card.payload["field_origins"]["price"]
    original_brand = card.payload["fields"]["attributes"]["brand"]
    original_brand_origin = card.payload["field_origins"]["attributes.brand"]

    # Изменение только пробелов не переводит статус в USER_INPUT.
    ws_only = cv.edit_card(session, card.card_id, field_edits={"title": f"  {original_title}  "})
    assert ws_only.card.payload["field_origins"]["title"] == original_title_origin
    assert "field_origin_baselines" not in ws_only.card.payload

    # Реальная правка переводит поля в USER_INPUT и запоминает baseline.
    edited = cv.edit_card(
        session,
        card.card_id,
        field_edits={"title": "Новое название", "attributes": {"brand": "ДругойБренд"}},
        price={"amount": "9999", "currency": "RUB"},
    )
    assert edited.created
    assert edited.card.payload["field_origins"]["title"] == "USER_INPUT"
    assert edited.card.payload["field_origins"]["price"] == "USER_INPUT"
    assert edited.card.payload["field_origins"]["attributes.brand"] == "USER_INPUT"
    assert edited.card.payload["field_origin_baselines"]["title"]["origin"] == original_title_origin

    # Возврат к исходным значениям восстанавливает исходные статусы и очищает baseline.
    reverted = cv.edit_card(
        session,
        card.card_id,
        field_edits={"title": f" {original_title} ", "attributes": {"brand": original_brand}},
        price={"amount": original_price["amount"], "currency": original_price["currency"]},
    )
    assert reverted.created
    assert reverted.card.payload["field_origins"]["title"] == original_title_origin
    assert reverted.card.payload["field_origins"]["price"] == original_price_origin
    assert reverted.card.payload["field_origins"]["attributes.brand"] == original_brand_origin
    assert "field_origin_baselines" not in reverted.card.payload


def test_regeneration_resets_field_origin_baseline(session: Session, make_card: Callable[..., ProductCard]) -> None:
    """Перегенерация поля сбрасывает сохранённый baseline этого поля."""
    card = make_card()
    edited = cv.edit_card(session, card.card_id, field_edits={"description": "Ручное описание"})
    assert "description" in edited.card.payload["field_origin_baselines"]

    class _DescGenerator:
        def generate(self, **kwargs: Any) -> dict[str, Any]:
            return {"description": "Свежее сгенерированное описание."}

    agent = CardContentAgent(load_profile(), generator=_DescGenerator())
    regen = cv.regenerate_fields(session, card.card_id, ["description"], agent=agent, locale="ru")
    assert regen.created
    assert regen.card.payload["field_origins"]["description"] != "USER_INPUT"
    assert "description" not in (regen.card.payload.get("field_origin_baselines") or {})


def test_restore_card_version_single_field_fx_and_full(
    session: Session, job: ProcessingJob, make_card: Callable[..., ProductCard]
) -> None:
    """Восстановление отдельного поля, старого снимка курсов FX и всей версии целиком."""
    first_fx = SnapshotExchangeRates(job.id, {("RUB", "USD"): Decimal("0.011"), ("RUB", "CNY"): Decimal("0.08")})
    second_fx = SnapshotExchangeRates(job.id, {("RUB", "USD"): Decimal("0.015"), ("RUB", "CNY"): Decimal("0.09")})
    card = make_card(snapshot=first_fx)
    v1_title = next(r for r in cv.list_locales(session, card) if r.locale == "ru").title

    fx1 = cv.apply_fx_snapshot(session, card.card_id, first_fx)
    v_fx1 = fx1.card.version
    edited = cv.edit_card(
        session,
        card.card_id,
        field_edits={"title": "Новое название"},
        locale_edits={"ru": {"title": "Новое название"}},
    )
    fx2 = cv.apply_fx_snapshot(session, card.card_id, second_fx)
    session.commit()
    assert edited.created and fx2.created

    # Подставляем только старое название из v1, курсы остаются от second_fx
    restored_title = cv.restore_card_version(
        session,
        card.card_id,
        source_version=1,
        expected_version=fx2.card.version,
        expected_fingerprint=fx2.card.fingerprint,
        fields=["title"],
        locale="ru",
    )
    assert restored_title.created
    restored_ru = next(r for r in cv.list_locales(session, restored_title.card) if r.locale == "ru")
    assert restored_ru.title == v1_title
    assert restored_title.card.payload["fx"]["snapshot_fingerprint"] == second_fx.fingerprint

    # Подставляем только старые курсы FX из v_fx1
    restored_fx = cv.restore_card_version(
        session,
        card.card_id,
        source_version=v_fx1,
        fields=["fx"],
    )
    assert restored_fx.created
    assert restored_fx.card.payload["fx"]["snapshot_fingerprint"] == first_fx.fingerprint

    # Подставляем всю версию edited.card.version целиком
    restored_all = cv.restore_card_version(
        session,
        card.card_id,
        source_version=edited.card.version,
    )
    assert restored_all.created
    restored_all_ru = next(r for r in cv.list_locales(session, restored_all.card) if r.locale == "ru")
    assert restored_all_ru.title == "Новое название"


def test_prune_old_versions_respects_limit(session: Session, make_card: Callable[..., ProductCard]) -> None:
    """История версий ограничивается лимитом MAX_CARD_VERSION_HISTORY, самые старые удаляются."""
    card = make_card()
    for idx in range(cv.MAX_CARD_VERSION_HISTORY + 4):
        cv.edit_card(session, card.card_id, field_edits={"title": f"Товар v{idx + 2}"})
    session.commit()

    versions = list(
        session.execute(
            select(ProductCard).where(ProductCard.card_id == card.card_id).order_by(ProductCard.version)
        ).scalars()
    )
    changes = list(
        session.execute(
            select(ProductCardChange)
            .where(ProductCardChange.card_id == card.card_id)
            .order_by(ProductCardChange.to_version)
        ).scalars()
    )
    assert len(versions) == cv.MAX_CARD_VERSION_HISTORY
    assert versions[-1].is_latest is True
    assert versions[0].version > 1
    assert len(changes) == cv.MAX_CARD_VERSION_HISTORY


def test_regenerate_fields_binds_to_target_locale_and_queues_pending_translations(
    session: Session, make_card: Callable[..., ProductCard]
) -> None:
    """Перегенерация на выбранной локали обновляет её (даже после ручных правок) и ставит доперевод другим."""
    card = make_card()
    cv.edit_card(
        session,
        card.card_id,
        locale_edits={
            "en": {"title": "Manual EN title", "description": "Manual EN description"},
            "zh-CN": {"title": "自定义标题"},
        },
    )

    class _EnTitleGenerator:
        def generate(self, **kwargs: Any) -> dict[str, Any]:
            assert kwargs["locale"] == "en"
            return {"title": "Regenerated English Title"}

    agent = CardContentAgent(load_profile(), generator=_EnTitleGenerator())
    regen = cv.regenerate_fields(session, card.card_id, ["title"], agent=agent, locale="en")
    assert regen.created

    locales_by_code = {row.locale: row for row in cv.list_locales(session, regen.card)}
    assert locales_by_code["en"].title == "Regenerated English Title"
    assert locales_by_code["en"].description == "Manual EN description"

    ru_pending = (locales_by_code["ru"].fields or {}).get("pending_translations") or {}
    assert ru_pending.get("title") == {"text": "Regenerated English Title", "source_locale": "en"}
    assert ru_pending.get("description") == {"text": "Manual EN description", "source_locale": "en"}

    assert locales_by_code["zh-CN"].title == "自定义标题"
    assert "pending_translations" not in (locales_by_code["zh-CN"].fields or {})


def test_regenerate_fields_keeps_lazy_locales_unmaterialized(
    session: Session, make_card: Callable[..., ProductCard]
) -> None:
    """Перегенерация в активной локали не создаёт отсутствующие ленивые локали."""
    card = make_card()
    for row in list(cv.list_locales(session, card)):
        if row.locale != "ru":
            session.delete(row)
    session.flush()

    class _RuDescGenerator:
        def generate(self, **kwargs: Any) -> dict[str, Any]:
            return {"description": "Новое описание на русском."}

    agent = CardContentAgent(load_profile(), generator=_RuDescGenerator())
    regen = cv.regenerate_fields(session, card.card_id, ["description"], agent=agent, locale="ru")
    assert regen.created
    assert [row.locale for row in cv.list_locales(session, regen.card)] == ["ru"]


def test_edit_card_without_locale_rows_builds_visible_locale(
    session: Session, make_card: Callable[..., ProductCard]
) -> None:
    """Правка карточки без строк локалей строит видимую строку с применёнными правками."""
    card = make_card()
    for row in list(cv.list_locales(session, card)):
        session.delete(row)
    session.flush()

    result = cv.edit_card(
        session,
        card.card_id,
        field_edits={"title": "Правка без локалей", "description": "Описание без локалей"},
    )
    assert result.created

    locales = cv.list_locales(session, result.card)
    assert locales, "видимая строка локали должна быть построена"
    original = next((row for row in locales if row.is_original), locales[0])
    assert original.title == "Правка без локалей"
    assert original.description == "Описание без локалей"
    assert (original.fields or {}).get("user_edited") is True


def test_edit_card_without_locale_rows_keeps_fallback_on_build_error(
    session: Session, make_card: Callable[..., ProductCard], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Ошибка сборки локалей не ломает правку: версия создаётся, карточка остаётся редактируемой."""
    card = make_card()
    for row in list(cv.list_locales(session, card)):
        session.delete(row)
    session.flush()

    import app.services.localization as localization_service

    def _boom(*_args: Any, **_kwargs: Any) -> list[dict[str, Any]]:
        raise RuntimeError("locale build failed")

    monkeypatch.setattr(localization_service, "build_locales", _boom)
    result = cv.edit_card(session, card.card_id, field_edits={"title": "После ошибки сборки"})
    assert result.created
    assert result.card.payload["fields"]["title"] == "После ошибки сборки"
    assert result.card.version == 2
