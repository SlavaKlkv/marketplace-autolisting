"""MarketplaceListingMapping: загрузка, валидация, fingerprint и воспроизводимый payload площадки.

Mapping — декларативная версионируемая конфигурация (YAML/JSON). Один и тот же mapping и один и тот же
набор карточек всегда дают байт-в-байт одинаковый payload: в нём нет времени, случайных значений и
зависимости от порядка входных карточек.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
import hashlib
import json
from pathlib import Path
import re
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator
from sqlalchemy.orm import Session
import yaml

from app.models import MarketplaceListingMapping

UNCLASSIFIED = "UNCLASSIFIED"
PAYLOAD_SCHEMA = "mpa.listing_payload/1"

_CODE_RE = re.compile(r"^[a-z0-9][a-z0-9_.-]*$")
_LOCALE_PLACEHOLDER = "{locale}"

Transform = Literal["none", "strip", "upper", "lower", "str", "decimal2", "int"]


class MappingValidationError(ValueError):
    """Mapping не прошёл валидацию схемы, fingerprint или версионной политики."""


class FieldRule(BaseModel):
    """Правило формирования одного поля payload из представления карточки."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    target: str = Field(min_length=1, max_length=128)
    source: str | None = None
    default: Any = None
    required: bool = False
    transform: Transform = "none"
    max_length: int | None = Field(default=None, ge=1)

    @model_validator(mode="after")
    def _source_or_default(self) -> FieldRule:
        """Правило без источника и без значения по умолчанию бессмысленно."""
        if self.source is None and self.default is None:
            raise ValueError(f"Поле {self.target!r}: нужен source или default")
        return self


class ListingMappingConfig(BaseModel):
    """Валидированная конфигурация MarketplaceListingMapping (без привязки к БД)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    code: str = Field(min_length=1, max_length=128)
    version: str = Field(min_length=1, max_length=64)
    status: Literal["ACTIVE", "DRAFT", "DEPRECATED"] = "ACTIVE"
    adapter_key: str = Field(min_length=1, max_length=64)
    marketplace_id: str = Field(min_length=1, max_length=64)
    external_category_id: str | None = Field(default=None, max_length=128)
    locale: str = Field(default="en", min_length=2, max_length=16)
    fallback_locales: list[str] = Field(default_factory=list)
    currency_code: str = Field(default="USD", min_length=3, max_length=3)
    category_map: dict[str, str] = Field(default_factory=dict)
    fields: list[FieldRule] = Field(min_length=1)
    fingerprint: str | None = None

    @field_validator("code")
    @classmethod
    def _code_format(cls, value: str) -> str:
        """Код mapping — безопасный идентификатор (используется в ключах S3 и URL)."""
        if not _CODE_RE.match(value):
            raise ValueError("code: допустимы a-z, 0-9, '_', '.', '-'")
        return value

    @field_validator("currency_code")
    @classmethod
    def _currency_upper(cls, value: str) -> str:
        """Валюта ISO 4217 в верхнем регистре."""
        if not value.isalpha():
            raise ValueError("currency_code должен состоять из 3 букв")
        return value.upper()

    @model_validator(mode="after")
    def _unique_targets(self) -> ListingMappingConfig:
        """Целевые поля payload не должны дублироваться."""
        targets = [rule.target for rule in self.fields]
        duplicates = sorted({t for t in targets if targets.count(t) > 1})
        if duplicates:
            raise ValueError(f"Дублирующиеся target: {duplicates}")
        return self


def _canonical_json(data: Any) -> str:
    """Канонический JSON: сортировка ключей, без пробелов, UTF-8 без экранирования."""
    return json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(",", ":"), default=str)


def compute_fingerprint(config: ListingMappingConfig) -> str:
    """SHA-256 канонического представления правил (поле fingerprint не участвует)."""
    body = config.model_dump(mode="json", exclude={"fingerprint"})
    return hashlib.sha256(_canonical_json(body).encode("utf-8")).hexdigest()


class ListingMapping(BaseModel):
    """Mapping вместе с проверенным fingerprint."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    config: ListingMappingConfig
    fingerprint: str

    @property
    def code(self) -> str:
        """Код mapping."""
        return self.config.code

    @property
    def version(self) -> str:
        """Версия mapping."""
        return self.config.version

    def descriptor(self) -> dict[str, str]:
        """Краткий идентификатор mapping для метаданных артефактов."""
        return {
            "code": self.config.code,
            "version": self.config.version,
            "fingerprint": self.fingerprint,
            "adapter_key": self.config.adapter_key,
            "marketplace_id": self.config.marketplace_id,
        }


def parse_mapping(data: Mapping[str, Any]) -> ListingMapping:
    """Валидирует словарь mapping и сверяет заявленный fingerprint с вычисленным."""
    try:
        config = ListingMappingConfig.model_validate(dict(data))
    except ValidationError as exc:
        raise MappingValidationError(f"Некорректный mapping: {exc}") from exc
    computed = compute_fingerprint(config)
    if config.fingerprint is not None and config.fingerprint != computed:
        raise MappingValidationError(
            f"fingerprint mapping {config.code}@{config.version} не совпадает с содержимым",
        )
    return ListingMapping(config=config, fingerprint=computed)


def load_mapping(path: Path) -> ListingMapping:
    """Читает YAML/JSON-файл mapping и валидирует его."""
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise MappingValidationError(f"Не удалось прочитать mapping {path}: {exc}") from exc
    try:
        raw = yaml.safe_load(text) if path.suffix.lower() in {".yaml", ".yml"} else json.loads(text)
    except (yaml.YAMLError, json.JSONDecodeError) as exc:
        raise MappingValidationError(f"Файл {path} не является корректным YAML/JSON: {exc}") from exc
    if not isinstance(raw, dict):
        raise MappingValidationError(f"Mapping {path} должен быть объектом")
    return parse_mapping(raw)


def find_mapping_file(code: str, directories: Iterable[Path]) -> Path | None:
    """Ищет файл mapping по коду в каталогах; код проверяется, чтобы исключить path traversal."""
    if not _CODE_RE.match(code):
        return None
    for directory in directories:
        for suffix in (".yaml", ".yml", ".json"):
            candidate = directory / f"{code}{suffix}"
            if candidate.is_file():
                return candidate
    return None


def upsert_mapping(session: Session, mapping: ListingMapping) -> MarketplaceListingMapping:
    """Идемпотентно сохраняет версию mapping; повторная запись той же версии с другим содержимым запрещена."""
    cfg = mapping.config
    existing = (
        session.query(MarketplaceListingMapping)
        .filter(MarketplaceListingMapping.code == cfg.code, MarketplaceListingMapping.version == cfg.version)
        .one_or_none()
    )
    if existing is not None:
        if existing.fingerprint != mapping.fingerprint:
            raise MappingValidationError(
                f"Версия {cfg.code}@{cfg.version} уже сохранена с другим содержимым; повысьте version",
            )
        return existing
    row = MarketplaceListingMapping(
        code=cfg.code,
        version=cfg.version,
        status=cfg.status,
        adapter_key=cfg.adapter_key,
        marketplace_id=cfg.marketplace_id,
        external_category_id=cfg.external_category_id,
        config=cfg.model_dump(mode="json", exclude={"fingerprint"}),
        fingerprint=mapping.fingerprint,
    )
    session.add(row)
    session.flush()
    return row


class ExportCard(BaseModel):
    """Неизменяемое представление ProductCard, достаточное для экспорта и mapping."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    card_id: UUID
    version: int = Field(ge=1)
    fingerprint: str
    approval_status: str = "PENDING"
    category_code: str | None = None
    category_path: str | None = None
    payload: dict[str, Any] = Field(default_factory=dict)
    locales: dict[str, dict[str, Any]] = Field(default_factory=dict)

    def view(self) -> dict[str, Any]:
        """Словарь, по которому резолвятся dotted-пути `source` из правил mapping."""
        return {
            "card_id": str(self.card_id),
            "version": self.version,
            "fingerprint": self.fingerprint,
            "approval_status": self.approval_status,
            "category_code": self.category_code,
            "category_path": self.category_path,
            "payload": self.payload,
            "locales": self.locales,
        }


def resolve_group(mapping: ListingMapping, category_code: str | None) -> str:
    """Группа категории: пустой или не описанный в category_map код попадает в UNCLASSIFIED."""
    code = (category_code or "").strip()
    if not code:
        return UNCLASSIFIED
    category_map = mapping.config.category_map
    if category_map and code not in category_map:
        return UNCLASSIFIED
    return code


def _dig(data: Any, path: str) -> Any:
    """Достаёт значение по dotted-пути из вложенных словарей; отсутствие даёт None."""
    current = data
    for part in path.split("."):
        if not isinstance(current, Mapping) or part not in current:
            return None
        current = current[part]
    return current


def _is_blank(value: Any) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def _resolve_source(view: Mapping[str, Any], source: str, locales: Sequence[str]) -> Any:
    """Резолвит источник; для `{locale}` перебирает локали по приоритету до первого непустого значения."""
    if _LOCALE_PLACEHOLDER not in source:
        return _dig(view, source)
    for locale in locales:
        value = _dig(view, source.replace(_LOCALE_PLACEHOLDER, locale))
        if not _is_blank(value):
            return value
    return None


def _apply_transform(value: Any, transform: Transform) -> Any:
    """Приводит значение к JSON-безопасному виду; Decimal сериализуются строкой без потери точности."""
    if transform == "none":
        return str(value) if isinstance(value, Decimal) else value
    if transform == "decimal2":
        try:
            amount = Decimal(str(value).strip())
        except InvalidOperation as exc:
            raise ValueError(f"не число: {value!r}") from exc
        if not amount.is_finite():
            raise ValueError(f"не конечное число: {value!r}")
        return str(amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
    if transform == "int":
        try:
            return int(Decimal(str(value).strip()))
        except InvalidOperation as exc:
            raise ValueError(f"не целое число: {value!r}") from exc
    text = str(value)
    if transform == "strip":
        return text.strip()
    if transform == "upper":
        return text.upper()
    if transform == "lower":
        return text.lower()
    return text


def _issue(code: str, field: str, severity: str) -> dict[str, str]:
    return {"code": code, "field": field, "severity": severity}


def _map_card(mapping: ListingMapping, card: ExportCard, locales: Sequence[str]) -> dict[str, Any]:
    """Формирует элемент payload для одной карточки с перечнем проблем валидации."""
    cfg = mapping.config
    view = card.view()
    listing: dict[str, Any] = {}
    issues: list[dict[str, str]] = []
    for rule in cfg.fields:
        raw = _resolve_source(view, rule.source, locales) if rule.source else None
        if _is_blank(raw):
            raw = rule.default
        if _is_blank(raw):
            listing[rule.target] = None
            if rule.required:
                issues.append(_issue("REQUIRED_FIELD_MISSING", rule.target, "ERROR"))
            continue
        try:
            value = _apply_transform(raw, rule.transform)
        except ValueError:
            listing[rule.target] = None
            issues.append(_issue("INVALID_VALUE", rule.target, "ERROR"))
            continue
        if rule.max_length is not None and isinstance(value, str) and len(value) > rule.max_length:
            value = value[: rule.max_length]
            issues.append(_issue("VALUE_TRUNCATED", rule.target, "WARNING"))
        listing[rule.target] = value

    group = resolve_group(mapping, card.category_code)
    if group == UNCLASSIFIED:
        issues.append(_issue("CATEGORY_UNCLASSIFIED", "category_code", "WARNING"))
    external_category = cfg.category_map.get(group, cfg.external_category_id)
    return {
        "card_id": str(card.card_id),
        "card_version": card.version,
        "card_fingerprint": card.fingerprint,
        "approval_status": card.approval_status,
        "group": group,
        "external_category_id": external_category,
        "ready": not any(i["severity"] == "ERROR" for i in issues),
        "issues": issues,
        "listing": listing,
    }


def _locale_chain(mapping: ListingMapping, locale: str | None) -> list[str]:
    """Приоритет локалей без повторов: запрошенная, локаль mapping, fallback."""
    chain: list[str] = []
    for item in [locale, mapping.config.locale, *mapping.config.fallback_locales]:
        if item and item not in chain:
            chain.append(item)
    return chain


def apply_mapping(
    mapping: ListingMapping,
    cards: Iterable[ExportCard],
    *,
    locale: str | None = None,
    currency_code: str | None = None,
) -> dict[str, Any]:
    """Применяет mapping к карточкам и возвращает детерминированный payload площадки.

    Порядок элементов не зависит от порядка входа: сначала именованные группы по алфавиту,
    затем UNCLASSIFIED, внутри группы — по card_id и версии.
    """
    chain = _locale_chain(mapping, locale)
    items = [_map_card(mapping, card, chain) for card in cards]
    items.sort(key=lambda it: (it["group"] == UNCLASSIFIED, it["group"], it["card_id"], it["card_version"]))
    return {
        "schema": PAYLOAD_SCHEMA,
        "mapping": mapping.descriptor(),
        "locale": chain[0],
        "currency_code": (currency_code or mapping.config.currency_code).upper(),
        "items": items,
    }
