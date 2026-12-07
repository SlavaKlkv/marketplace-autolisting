"""Card Content Agent: генерация ограниченных полей карточки только из подтверждённых фактов.

Конвейер: генератор (детерминированный шаблон или `ModelProvider`) → строгая Pydantic-схема
`extra='forbid'` → семантическая постпроверка (числа, ссылки на факты, неподтверждаемые утверждения,
длины) → слияние только подтверждённых данных. Невалидное поле заменяется детерминированным
шаблоном, а не публикуется. Перегенерация инкрементальна: пересоздаются только поля, зависящие от
изменившихся фактов, и никогда не затираются поля, отредактированные пользователем.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from decimal import Decimal
import re
from typing import Any, Protocol
from uuid import UUID, uuid4

from pydantic import Field, ValidationError

from app.agents.contracts import AgentModel, CardContentInput, CardContentResult
from app.domain.card_fingerprint import card_fingerprint, to_jsonable
from app.domain.normalization import normalize_currency, parse_decimal_amount
from app.providers.contracts import ModelProvider
from app.schemas.domain import ProductCardVersionContract
from app.services.content_profile import ContentLimits, ContentProfileContract, default_content_profile

GENERATED_TEXT_FIELDS: tuple[str, ...] = ("title", "short_description", "description", "bullets")
ORIGIN_GENERATED = "GENERATED"
ORIGIN_USER = "USER_INPUT"
DEFAULT_FACT_ORIGIN = "SOURCE_DOCUMENT"

# Ключи фактов, которые становятся атрибутами карточки дословно
ATTRIBUTE_KEYS: tuple[str, ...] = ("brand", "model_code", "color", "material", "dimensions", "weight", "warranty")
_BULLET_KEYS: tuple[str, ...] = ("color", "material", "dimensions", "weight", "warranty")

FACT_LABELS: dict[str, dict[str, str]] = {
    "brand": {"ru": "Бренд", "en": "Brand", "zh-CN": "品牌"},
    "model_code": {"ru": "Модель", "en": "Model", "zh-CN": "型号"},
    "color": {"ru": "Цвет", "en": "Color", "zh-CN": "颜色"},
    "material": {"ru": "Материал", "en": "Material", "zh-CN": "材质"},
    "dimensions": {"ru": "Размеры", "en": "Dimensions", "zh-CN": "尺寸"},
    "weight": {"ru": "Вес", "en": "Weight", "zh-CN": "重量"},
    "warranty": {"ru": "Гарантия", "en": "Warranty", "zh-CN": "保修"},
}

# Утверждение → факт, без которого оно недопустимо (None — запрещено всегда, если нет в самих фактах)
UNVERIFIABLE_CLAIMS: dict[str, str | None] = {
    "гарантия": "warranty",
    "warranty": "warranty",
    "保修": "warranty",
    "сертифицирован": "certification",
    "certified": "certification",
    "лучший": None,
    "best": None,
    "№1": None,
    "#1": None,
}

_NUMBER_RE = re.compile(r"\d+(?:[.,]\d+)?")
_THOUSANDS_RE = re.compile(r"(?<=\d)[ \u00a0](?=\d{3}(?!\d))")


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


class CategoryAssignment(AgentModel):
    """Категория по внутренней схеме и сработавшие ключевые слова."""

    code: str
    path: str
    matched: list[str] = Field(default_factory=list)


class CardTextGenerator(Protocol):
    """Источник кандидатов текста; результат всегда проходит схему и постпроверку."""

    def generate(
        self,
        *,
        facts: dict[str, Any],
        fields: Sequence[str],
        profile: ContentProfileContract,
        locale: str,
    ) -> dict[str, Any]:
        """Возвращает словарь кандидатов, совместимый с `GeneratedCardFields`."""
        ...


def _clean_facts(facts: Mapping[str, Any]) -> dict[str, Any]:
    """JSON-совместимые факты без пустых значений."""
    cleaned: dict[str, Any] = {}
    for key, value in facts.items():
        normalized = to_jsonable(value)
        if normalized is None or (isinstance(normalized, str) and not normalized.strip()):
            continue
        cleaned[str(key)] = normalized.strip() if isinstance(normalized, str) else normalized
    return cleaned


def _truncate(text: str, limit: int) -> str:
    """Обрезка по границе слова до `limit` символов."""
    if len(text) <= limit:
        return text
    cut = text[:limit].rsplit(" ", 1)[0].rstrip(" ,;:.-")
    return cut or text[:limit]


def label(key: str, locale: str) -> str:
    """Локализованная подпись факта (при неизвестной локали — русская, затем ключ)."""
    labels = FACT_LABELS.get(key, {})
    return labels.get(locale) or labels.get("ru") or key


def attributes_from_facts(facts: Mapping[str, Any]) -> dict[str, str]:
    """Атрибуты карточки берутся из подтверждённых фактов дословно."""
    return {key: str(facts[key]) for key in ATTRIBUTE_KEYS if key in facts}


class DeterministicCardGenerator:
    """Шаблонный генератор без LLM: собирает текст из фактов, сохраняя их значения дословно."""

    def generate(
        self,
        *,
        facts: dict[str, Any],
        fields: Sequence[str],
        profile: ContentProfileContract,
        locale: str,
    ) -> dict[str, Any]:
        limits = profile.config.limits
        out: dict[str, Any] = {"used_facts": []}
        used: list[str] = out["used_facts"]
        title_parts: list[str] = []
        for key in ("brand", "title", "model_code"):
            value = facts.get(key)
            if value is not None and str(value) not in title_parts:
                title_parts.append(str(value))
                used.append(key)
        title = _truncate(" ".join(title_parts), limits.title_max_length)
        if "title" in fields and title:
            out["title"] = title
        specs = [f"{label(key, locale)}: {facts[key]}" for key in _BULLET_KEYS if key in facts]
        if "short_description" in fields and title:
            out["short_description"] = _truncate("; ".join([title, *specs[:2]]), limits.short_description_max_length)
        if "description" in fields:
            source_description = facts.get("description")
            if source_description is not None:
                out["description"] = _truncate(str(source_description), limits.description_max_length)
                used.append("description")
            elif title:
                out["description"] = _truncate("\n".join([title, *specs]), limits.description_max_length)
        if "bullets" in fields and specs:
            out["bullets"] = [_truncate(item, limits.bullet_max_length) for item in specs[: limits.bullets_max]]
            used.extend(key for key in _BULLET_KEYS if key in facts)
        out["used_facts"] = sorted(set(used))
        return out


class ProviderCardGenerator:
    """Генератор на `ModelProvider`: промпт ограничивает ответ фактами, схема валидируется агентом."""

    def __init__(self, provider: ModelProvider) -> None:
        self._provider = provider
        self.calls = 0

    def generate(
        self,
        *,
        facts: dict[str, Any],
        fields: Sequence[str],
        profile: ContentProfileContract,
        locale: str,
    ) -> dict[str, Any]:
        self.calls += 1
        prompt = (
            "Сгенерируй поля товарной карточки ТОЛЬКО из переданных подтверждённых фактов. "
            "Не добавляй чисел, характеристик и утверждений, которых нет в фактах."
        )
        return self._provider.generate_structured(
            prompt=prompt,
            schema_name="GeneratedCardFields",
            payload={
                "facts": facts,
                "fields": list(fields),
                "locale": locale,
                "tone": profile.config.tone,
                "limits": profile.config.limits.model_dump(),
            },
        )


def _normalize_number(token: str) -> str:
    """Каноническая форма числа: `5,0` и `5.00` совпадают с `5`."""
    value = Decimal(token.replace(",", "."))
    return format(value.normalize(), "f")


def extract_numbers(text: str) -> set[str]:
    """Нормализованные числа из текста (пробелы-разделители тысяч схлопываются)."""
    collapsed = _THOUSANDS_RE.sub("", text)
    return {_normalize_number(token) for token in _NUMBER_RE.findall(collapsed)}


def _facts_corpus(facts: Mapping[str, Any]) -> str:
    return " ".join(str(value) for value in facts.values())


def _check_text(text: str, facts: Mapping[str, Any], corpus: str, numbers: set[str], limit: int) -> str | None:
    """Код нарушения для одного текста либо None."""
    if len(text) > limit:
        return "LENGTH_EXCEEDED"
    unknown = extract_numbers(text) - numbers
    if unknown:
        return "UNCONFIRMED_NUMBER:" + ",".join(sorted(unknown))
    lowered, corpus_lowered = text.lower(), corpus.lower()
    for marker, required in UNVERIFIABLE_CLAIMS.items():
        if marker in lowered and marker not in corpus_lowered and (required is None or required not in facts):
            return f"UNVERIFIABLE_CLAIM:{marker}"
    return None


def semantic_postcheck(
    candidate: GeneratedCardFields,
    requested: Sequence[str],
    facts: Mapping[str, Any],
    limits: ContentLimits,
) -> PostCheckResult:
    """Принимает только значения, подтверждённые фактами; остальное отклоняет с причиной."""
    result = PostCheckResult()
    corpus = _facts_corpus(facts)
    numbers = extract_numbers(corpus)
    unknown_refs = [key for key in candidate.used_facts if key not in facts]
    if unknown_refs:
        result.violations.append(
            PostCheckViolation(field="*", code="UNKNOWN_FACT_REFERENCE", detail=",".join(sorted(unknown_refs)))
        )
    # Атрибуты ИИ принимаются только при точном совпадении с подтверждённым фактом
    result.dropped_attributes = sorted(
        key for key, value in candidate.attributes.items() if key not in facts or str(facts[key]) != value
    )
    for key in result.dropped_attributes:
        result.violations.append(PostCheckViolation(field=f"attributes.{key}", code="UNCONFIRMED_ATTRIBUTE"))

    max_lengths = {
        "title": limits.title_max_length,
        "short_description": limits.short_description_max_length,
        "description": limits.description_max_length,
    }
    for name in requested:
        if name == "bullets":
            accepted_bullets: list[str] = []
            for bullet in candidate.bullets[: limits.bullets_max]:
                problem = _check_text(bullet, facts, corpus, numbers, limits.bullet_max_length)
                if problem:
                    code, _, detail = problem.partition(":")
                    result.violations.append(PostCheckViolation(field=name, code=code, detail=detail))
                else:
                    accepted_bullets.append(bullet)
            if accepted_bullets:
                result.fields[name] = accepted_bullets
            else:
                result.rejected_fields.append(name)
            continue
        text = getattr(candidate, name, None)
        if not text:
            result.rejected_fields.append(name)
            continue
        problem = _check_text(text, facts, corpus, numbers, max_lengths[name])
        if problem:
            code, _, detail = problem.partition(":")
            result.violations.append(PostCheckViolation(field=name, code=code, detail=detail))
            result.rejected_fields.append(name)
        else:
            result.fields[name] = text
    return result


def categorize(facts: Mapping[str, Any], profile: ContentProfileContract) -> CategoryAssignment:
    """Категория по внутренней схеме: правило с наибольшим числом совпавших ключевых слов."""
    haystack = " ".join(str(facts.get(key, "")) for key in ("title", "description", "category")).lower()
    best: tuple[int, CategoryAssignment] | None = None
    for rule in profile.config.categories:
        matched = [word for word in rule.keywords if word.lower() in haystack]
        if matched and (best is None or len(matched) > best[0]):
            best = (len(matched), CategoryAssignment(code=rule.code, path=rule.path, matched=matched))
    if best is not None:
        return best[1]
    fallback = profile.config.fallback_category
    return CategoryAssignment(code=fallback.code, path=fallback.path)


def changed_fact_keys(old: Mapping[str, Any], new: Mapping[str, Any]) -> set[str]:
    """Ключи фактов, значение которых добавлено, удалено или изменено."""
    return {key for key in set(old) | set(new) if to_jsonable(old.get(key)) != to_jsonable(new.get(key))}


def plan_regeneration(
    changed: set[str],
    profile: ContentProfileContract,
    origins: Mapping[str, str] | None = None,
) -> list[str]:
    """Поля, зависящие от изменившихся фактов; поля, правленые пользователем, не затрагиваются."""
    locked = {name for name, origin in (origins or {}).items() if origin == ORIGIN_USER}
    dependencies = profile.config.field_dependencies
    return [
        name
        for name in GENERATED_TEXT_FIELDS
        if name not in locked and changed.intersection(dependencies.get(name, []))
    ]


class CardContentAgent:
    """Генерирует и инкрементально перегенерирует поля карточки из `confirmed_facts`."""

    def __init__(
        self,
        profile: ContentProfileContract | None = None,
        generator: CardTextGenerator | None = None,
    ) -> None:
        self.profile = profile or default_content_profile()
        self._generator: CardTextGenerator = generator or DeterministicCardGenerator()
        self._fallback = DeterministicCardGenerator()
        self.model_calls = 0

    def _validated_candidate(
        self, facts: dict[str, Any], fields: Sequence[str], locale: str, issues: list[dict[str, Any]]
    ) -> GeneratedCardFields | None:
        try:
            raw = self._generator.generate(facts=facts, fields=fields, profile=self.profile, locale=locale)
            return GeneratedCardFields.model_validate(raw)
        except ValidationError as exc:
            issues.append({"code": "AI_SCHEMA_INVALID", "detail": str(exc.error_count())})
            return None

    def _generate_fields(
        self, facts: dict[str, Any], fields: Sequence[str], locale: str
    ) -> tuple[dict[str, Any], list[dict[str, Any]], list[str]]:
        """Кандидат → схема → постпроверка → детерминированный fallback для отклонённых полей."""
        issues: list[dict[str, Any]] = []
        limits = self.profile.config.limits
        accepted: dict[str, Any] = {}
        pending = list(fields)
        candidate = self._validated_candidate(facts, pending, locale, issues)
        self.model_calls = int(getattr(self._generator, "calls", 0))
        if candidate is not None:
            checked = semantic_postcheck(candidate, pending, facts, limits)
            issues.extend(v.model_dump() for v in checked.violations)
            accepted.update(checked.fields)
            pending = [name for name in pending if name not in accepted]
        fallback_fields: list[str] = []
        if pending:
            raw = self._fallback.generate(facts=facts, fields=pending, profile=self.profile, locale=locale)
            fallback_candidate = GeneratedCardFields.model_validate(raw)
            checked = semantic_postcheck(fallback_candidate, pending, facts, limits)
            accepted.update(checked.fields)
            fallback_fields = [name for name in pending if name in checked.fields]
            for name in checked.rejected_fields:
                issues.append({"field": name, "code": "FIELD_UNAVAILABLE"})
        return accepted, issues, fallback_fields

    def run(
        self,
        payload: CardContentInput,
        *,
        locale: str = "ru",
        previous: Mapping[str, Any] | None = None,
        fields: Sequence[str] | None = None,
        card_id: UUID | None = None,
        version: int = 1,
    ) -> CardContentResult:
        """Строит версию карточки; при `previous` перегенерирует только затронутые поля."""
        facts = _clean_facts(payload.confirmed_facts)
        prev_fields: dict[str, Any] = dict((previous or {}).get("fields") or {})
        origins: dict[str, str] = dict((previous or {}).get("field_origins") or {})
        if fields is not None:
            targets = [name for name in fields if name in GENERATED_TEXT_FIELDS]
        elif previous is not None:
            old_facts: Mapping[str, Any] = previous.get("facts") or {}
            targets = plan_regeneration(changed_fact_keys(old_facts, facts), self.profile, origins)
        else:
            targets = list(GENERATED_TEXT_FIELDS)

        generated: dict[str, Any] = {}
        issues: list[dict[str, Any]] = []
        fallback_fields: list[str] = []
        if targets:
            generated, issues, fallback_fields = self._generate_fields(facts, targets, locale)

        merged_fields: dict[str, Any] = {
            name: prev_fields[name] for name in GENERATED_TEXT_FIELDS if name in prev_fields
        }
        for name in targets:
            if name in generated:
                merged_fields[name] = generated[name]
                origins[name] = ORIGIN_GENERATED
            else:
                merged_fields.pop(name, None)
                origins.pop(name, None)
        merged_fields["attributes"] = attributes_from_facts(facts)
        for key in merged_fields["attributes"]:
            origins[f"attributes.{key}"] = payload.fact_origins.get(key, DEFAULT_FACT_ORIGIN)

        category_locked = origins.get("category") == ORIGIN_USER
        if category_locked and previous is not None:
            category = dict(previous.get("category") or {})
        else:
            category = categorize(facts, self.profile).model_dump()
            origins["category"] = ORIGIN_GENERATED
        price = self._price(facts)
        if price is not None:
            origins["price"] = payload.fact_origins.get("price", DEFAULT_FACT_ORIGIN)

        card_payload: dict[str, Any] = {
            "schema_version": 1,
            "facts": facts,
            "fields": merged_fields,
            "field_origins": origins,
            "category": category,
            "price": price,
            "media": dict((previous or {}).get("media") or {"primary": None, "excluded": []}),
            "fx": (previous or {}).get("fx"),
            "content_profile": {
                "code": self.profile.code,
                "version": self.profile.version,
                "fingerprint": self.profile.fingerprint,
            },
            "generation": {
                "locale": locale,
                "regenerated_fields": targets,
                "fallback_fields": fallback_fields,
                "issues": issues,
            },
        }
        contract = ProductCardVersionContract(
            card_id=card_id or uuid4(),
            version=version,
            fingerprint=card_fingerprint(card_payload),
            payload=to_jsonable(card_payload),
        )
        return CardContentResult(card=contract, generated_fields=[name for name in targets if name in generated])

    @staticmethod
    def _price(facts: Mapping[str, Any]) -> dict[str, str] | None:
        """Цена карточки: Decimal-строка и ISO 4217 валюта из подтверждённых фактов."""
        amount = parse_decimal_amount(facts.get("price"))
        currency = normalize_currency(str(facts["currency"])) if "currency" in facts else None
        if amount is None or currency is None:
            return None
        return {"amount": format(amount, "f"), "currency": currency}
