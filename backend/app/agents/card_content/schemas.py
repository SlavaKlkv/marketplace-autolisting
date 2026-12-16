from __future__ import annotations

from collections.abc import Sequence
from typing import Any, Protocol

from pydantic import ConfigDict, Field

from app.agents.contracts import AgentModel
from app.services.content_profile import ContentProfileContract


class GeneratedCardFields(AgentModel):
    """Жёсткая схема ответа генератора: любые лишние ключи отклоняются (`extra='forbid'`)."""

    title: str | None = Field(default=None, max_length=500)
    short_description: str | None = Field(default=None, max_length=1000)
    description: str | None = Field(default=None, max_length=10000)
    bullets: list[str] = Field(default_factory=list, max_length=50)
    attributes: dict[str, str] = Field(default_factory=dict)
    used_facts: list[str] = Field(default_factory=list)


class PostCheckViolation(AgentModel):
    """Нарушение семантической постпроверки конкретного поля."""

    field: str
    code: str
    detail: str = ""


class PostCheckResult(AgentModel):
    """Результат постпроверки: принятые значения и причины отклонения остальных."""

    fields: dict[str, Any] = Field(default_factory=dict)
    violations: list[PostCheckViolation] = Field(default_factory=list)
    rejected_fields: list[str] = Field(default_factory=list)
    dropped_attributes: list[str] = Field(default_factory=list)


class CategorySuggestion(AgentModel):
    """Кандидат категории из открытых источников или сгенерированный моделью."""

    code: str
    path: str
    origin: str
    source_url: str | None = None
    source_domain: str | None = None


class CategoryAssignment(AgentModel):
    """Категория по внутренней схеме, сработавшие ключевые слова, источник и предложения."""

    code: str
    path: str
    matched: list[str] = Field(default_factory=list)
    origin: str = "DETERMINISTIC"
    suggestions: list[CategorySuggestion] = Field(default_factory=list)


class GeneratedCategory(AgentModel):
    """Схема ответа LLM при генерации категории, когда правила и веб-поиск не дали результата."""

    model_config = ConfigDict(extra="ignore")

    path: str | None = Field(default=None, max_length=512)
    alternatives: list[str] = Field(default_factory=list, max_length=5)


class CardTextGenerator(Protocol):
    """Источник кандидатов текста; результат всегда проходит схему и постпроверку."""

    def generate(
        self,
        *,
        facts: dict[str, Any],
        fields: Sequence[str],
        profile: ContentProfileContract,
        locale: str,
        task_instructions: str | None = None,
    ) -> dict[str, Any]:
        """Возвращает словарь кандидатов, совместимый с `GeneratedCardFields`."""
        ...
