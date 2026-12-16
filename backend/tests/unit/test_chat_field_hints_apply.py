"""Применение chat_field_hints к карточкам задачи."""

from __future__ import annotations

from collections.abc import Iterator
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest
from sqlalchemy import create_engine
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.agents.card_content import CardContentAgent
from app.agents.contracts import CardContentInput
from app.channels.chat_card_ops import (
    apply_hints_to_card,
    apply_job_chat_field_hints,
    store_job_chat_field_hints,
)
from app.channels.chat_clarify import ClarificationKind
from app.channels.chat_field_hints import ChatFieldHints
from app.channels.telegram_session import ChatSessionStore
from app.models import Base, ProcessingJob
from app.services.card_versioning import create_card, get_latest_card
from app.services.content_profile import load_content_profile_file
from app.services.localization import build_locales

PROFILE_PATH = Path(__file__).resolve().parents[1] / "fixtures" / "content_profiles" / "default.yaml"


@compiles(JSONB, "sqlite")
def _jsonb_as_json(_type: Any, _compiler: Any, **_kw: Any) -> str:
    return "JSON"


@pytest.fixture
def session() -> Iterator[Session]:
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        poolclass=StaticPool,
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(engine, expire_on_commit=False)
    with factory() as db:
        yield db
    engine.dispose()


def _make_job_and_card(session: Session, *, facts: dict[str, Any] | None = None) -> tuple[ProcessingJob, Any]:
    job = ProcessingJob(
        workflow_status="READY_FOR_REVIEW",
        max_ai_budget=Decimal("5"),
        ai_budget_currency="USD",
        settings_snapshot={},
    )
    session.add(job)
    session.commit()
    profile = load_content_profile_file(PROFILE_PATH)
    agent = CardContentAgent(profile)
    base_facts = {
        "title": "Наушники",
        "brand": "Beats",
        "description": "Беспроводные наушники.",
        **(facts or {}),
    }
    result = agent.run(CardContentInput(processing_job_id=job.id, product_id=uuid4(), confirmed_facts=base_facts))
    locales = build_locales(result.card.payload, profile=profile)
    card = create_card(session, processing_job_id=job.id, contract=result.card, locales=locales)
    session.commit()
    return job, card


def test_apply_job_hints_sets_price_and_sku(session: Session) -> None:
    job, card = _make_job_and_card(session)
    store_job_chat_field_hints(
        job,
        ChatFieldHints(price_amount="23000", currency="RUB", sku="HD-590"),
    )
    session.commit()

    applied = apply_job_chat_field_hints(session, job)
    session.commit()
    assert applied >= 1
    assert (job.settings_snapshot or {}).get("chat_field_hints", {}).get("applied") is True

    latest = get_latest_card(session, card.card_id)
    payload = latest.payload if isinstance(latest.payload, dict) else {}
    price = payload.get("price") or {}
    assert str(price.get("amount")) == "23000"
    assert price.get("currency") == "RUB"
    facts = payload.get("facts") or {}
    assert facts.get("sku") == "HD-590"


def test_apply_job_hints_waits_when_no_cards(session: Session) -> None:
    job = ProcessingJob(workflow_status="PROCESSING", settings_snapshot={})
    session.add(job)
    session.commit()
    store_job_chat_field_hints(job, ChatFieldHints(price_amount="100", currency="USD"))
    session.commit()
    assert apply_job_chat_field_hints(session, job) == 0
    assert (job.settings_snapshot or {}).get("chat_field_hints", {}).get("applied") is not True


def test_apply_hints_description_and_title(session: Session) -> None:
    _job, card = _make_job_and_card(session)
    changed = apply_hints_to_card(
        session,
        card.card_id,
        ChatFieldHints(title="Новое название", description="Новое описание для витрины"),
    )
    session.commit()
    assert changed is True
    latest = get_latest_card(session, card.card_id)
    fields = (latest.payload or {}).get("fields") or {}
    assert fields.get("title") == "Новое название"
    assert fields.get("description") == "Новое описание для витрины"
    # Правка из чата попадает в видимую строку локали, которую показывает UI.
    from app.services.card_versioning.queries import list_locales

    locales = list_locales(session, latest)
    assert locales, "у карточки должна быть строка локали"
    original = next((row for row in locales if row.is_original), locales[0])
    assert original.title == "Новое название"
    assert original.description == "Новое описание для витрины"


def test_session_clarification_and_pending_hints() -> None:
    store = ChatSessionStore()
    chat_id = 42
    token = store.stash_clarification(
        chat_id,
        kind=ClarificationKind.FIELD_ROLE,
        text="23000",
        ambiguous_token="23000",
    )
    pending = store.take_clarification(chat_id, token)
    assert pending is not None
    assert pending.kind == ClarificationKind.FIELD_ROLE
    assert store.take_clarification(chat_id, token) is None

    store.store_pending_field_hints(chat_id, {"price_amount": "23000", "currency": "RUB"})
    hints = store.take_pending_field_hints(chat_id)
    assert hints == {"price_amount": "23000", "currency": "RUB"}
    assert store.take_pending_field_hints(chat_id) is None


def test_apply_hints_falls_back_to_first_locale_when_no_original(session: Session) -> None:
    """Если у карточки нет строки исходной локали, правка попадает в первую доступную локаль."""
    _job, card = _make_job_and_card(session)
    from app.services.card_versioning.queries import list_locales

    latest = get_latest_card(session, card.card_id)
    for row in list_locales(session, latest):
        if row.is_original:
            row.is_original = False
    session.flush()

    changed = apply_hints_to_card(session, card.card_id, ChatFieldHints(title="Фолбэк-название"))
    session.commit()
    assert changed is True

    latest = get_latest_card(session, card.card_id)
    locales = list_locales(session, latest)
    assert locales
    fallback = locales[0]
    assert fallback.title == "Фолбэк-название"
