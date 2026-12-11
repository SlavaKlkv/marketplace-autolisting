"""Свободный запрос пользователя применяется через перегенерацию с task_instructions."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from sqlalchemy.orm import Session

from app.agents.card_content import CardContentAgent
from app.models import ProcessingJob, ProductCard
from app.services import card_versioning as cv
from tests.unit.stage5.conftest import load_profile


def test_apply_user_request_forwards_merged_instructions(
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
    cv.apply_user_request(session, card.card_id, "сделай описание короче", agent=spy_agent)
    assert len(seen) == 1
    assert seen[0] is not None
    assert "выделить бренд" in seen[0]
    assert "сделай описание короче" in seen[0]


def test_apply_user_request_targets_single_field(session: Session, make_card: Callable[..., ProductCard]) -> None:
    card = make_card()
    seen_fields: list[list[str]] = []
    real_agent = CardContentAgent(load_profile())

    class _SpyGenerator:
        def generate(self, **kwargs: Any) -> dict[str, Any]:
            seen_fields.append(list(kwargs["fields"]))
            return real_agent._fallback.generate(
                facts=kwargs["facts"],
                fields=kwargs["fields"],
                profile=kwargs["profile"],
                locale=kwargs["locale"],
                task_instructions=kwargs.get("task_instructions"),
            )

    spy_agent = CardContentAgent(load_profile(), generator=_SpyGenerator())
    cv.apply_user_request(session, card.card_id, "короче", target_field="title", agent=spy_agent)
    assert seen_fields == [["title"]]
