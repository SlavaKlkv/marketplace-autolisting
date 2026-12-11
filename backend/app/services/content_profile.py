"""ContentProfile: загрузка YAML/JSON профилей контента карточек и регистрация версий в PostgreSQL."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from app.config import Settings

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session
import yaml

from app.models import ContentProfile


class ContentLimits(BaseModel):
    """Жёсткие ограничения длины сгенерированных полей."""

    model_config = ConfigDict(extra="forbid")

    title_max_length: int = Field(default=120, ge=10)
    short_description_max_length: int = Field(default=200, ge=10)
    description_max_length: int = Field(default=2000, ge=50)
    bullets_max: int = Field(default=8, ge=0)
    bullet_max_length: int = Field(default=160, ge=10)


class CategoryRule(BaseModel):
    """Правило внутренней категоризации по ключевым словам."""

    model_config = ConfigDict(extra="forbid")

    code: str = Field(min_length=1)
    path: str = Field(min_length=1)
    localized_paths: dict[str, str] = Field(default_factory=dict)
    keywords: list[str] = Field(default_factory=list)

    def path_for_locale(self, locale: str) -> str:
        """Возвращает путь категории для указанной локали с фолбэком на основной `path`."""
        return self.localized_paths.get(locale) or self.path


class FallbackCategory(BaseModel):
    """Категория по умолчанию, если ни одно правило не сработало."""

    model_config = ConfigDict(extra="forbid")

    code: str = "UNCATEGORIZED"
    path: str = "Без категории"
    localized_paths: dict[str, str] = Field(default_factory=dict)

    def path_for_locale(self, locale: str) -> str:
        """Возвращает путь категории по умолчанию для указанной локали."""
        return self.localized_paths.get(locale) or self.path


class ReadinessRules(BaseModel):
    """Обязательные поля для предварительной готовности к публикации."""

    model_config = ConfigDict(extra="forbid")

    required_fields: list[str] = Field(default_factory=lambda: ["title", "description", "price", "category"])
    min_media: int = Field(default=1, ge=0)


class ContentProfileConfig(BaseModel):
    """Типизированное содержимое `config` профиля контента (лишние ключи запрещены)."""

    model_config = ConfigDict(extra="forbid")

    tone: str = "neutral_factual"
    require_verified_facts_only: bool = True
    default_locale: str = "ru"
    locales: list[str] = Field(default_factory=lambda: ["ru", "en", "zh-CN"])
    limits: ContentLimits = Field(default_factory=ContentLimits)
    field_dependencies: dict[str, list[str]] = Field(default_factory=dict)
    categories: list[CategoryRule] = Field(default_factory=list)
    fallback_category: FallbackCategory = Field(default_factory=FallbackCategory)
    readiness: ReadinessRules = Field(default_factory=ReadinessRules)


class ContentProfileContract(BaseModel):
    """Профиль контента: идентификатор, версия, fingerprint и валидированный конфиг."""

    model_config = ConfigDict(extra="forbid")

    code: str
    version: str
    title: str
    status: str = "ACTIVE"
    fingerprint: str
    config: ContentProfileConfig = Field(default_factory=ContentProfileConfig)


def fingerprint_config(config: ContentProfileConfig) -> str:
    """SHA-256 канонического JSON конфига (порядок ключей и пробелы не влияют)."""
    payload = json.dumps(config.model_dump(mode="json"), sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def default_content_profile() -> ContentProfileContract:
    """Встроенный профиль на случай отсутствия файлов конфигурации."""
    config = ContentProfileConfig(
        field_dependencies={
            "title": ["brand", "model_code", "title"],
            "short_description": ["brand", "title", "color", "material"],
            "description": ["brand", "model_code", "title", "color", "material", "dimensions", "description"],
            "bullets": ["color", "material", "dimensions", "weight", "warranty"],
        }
    )
    return ContentProfileContract(
        code="default",
        version="builtin",
        title="Встроенный профиль контента",
        fingerprint=fingerprint_config(config),
        config=config,
    )


def load_content_profile_file(path: Path) -> ContentProfileContract:
    """Читает и валидирует файл профиля контента (YAML/JSON), как `load_profile_file` для каталогов."""
    raw_text = path.read_text(encoding="utf-8")
    data: Any = yaml.safe_load(raw_text) if path.suffix.lower() in {".yaml", ".yml"} else json.loads(raw_text)
    if not isinstance(data, dict):
        raise ValueError(f"Профиль контента {path} должен быть объектом JSON/YAML")
    raw_config = data.get("config")
    config_data: dict[str, Any] = raw_config if isinstance(raw_config, dict) else {}
    config = ContentProfileConfig.model_validate(config_data)
    code = str(data.get("code") or path.stem)
    return ContentProfileContract(
        code=code,
        version=str(data.get("version") or "1"),
        title=str(data.get("title") or code),
        status=str(data.get("status") or "ACTIVE"),
        fingerprint=fingerprint_config(config),
        config=config,
    )


def upsert_content_profile(session: Session, contract: ContentProfileContract) -> ContentProfile:
    """Создаёт или обновляет версию профиля контента в PostgreSQL."""
    existing = (
        session.query(ContentProfile)
        .filter(ContentProfile.code == contract.code, ContentProfile.version == contract.version)
        .one_or_none()
    )
    config_json = contract.config.model_dump(mode="json")
    if existing is None:
        existing = ContentProfile(
            code=contract.code,
            version=contract.version,
            status=contract.status,
            config=config_json,
            fingerprint=contract.fingerprint,
        )
        session.add(existing)
    else:
        existing.status = contract.status
        existing.config = config_json
        existing.fingerprint = contract.fingerprint
    session.flush()
    return existing


def load_content_profiles_from_directory(session: Session, directory: Path) -> list[ContentProfile]:
    """Загружает все YAML/JSON профили контента из каталога `configs/content_profiles`."""
    loaded: list[ContentProfile] = []
    for path in sorted(directory.glob("*")):
        if path.suffix.lower() not in {".yaml", ".yml", ".json"}:
            continue
        loaded.append(upsert_content_profile(session, load_content_profile_file(path)))
    return loaded


def resolve_content_profile(directory: Path, code: str = "default") -> ContentProfileContract:
    """Находит профиль по коду в каталоге; при отсутствии возвращает встроенный."""
    if directory.is_dir():
        for path in sorted(directory.glob("*")):
            if path.suffix.lower() not in {".yaml", ".yml", ".json"}:
                continue
            contract = load_content_profile_file(path)
            if contract.code == code:
                return contract
    return default_content_profile()


def resolve_content_profile_for_settings(settings: Settings) -> ContentProfileContract:
    """Активный профиль контента: смонтированный каталог → каталог репозитория → встроенный."""
    for directory in (
        Path(settings.content_profiles_dir),
        Path(__file__).resolve().parents[3] / "configs" / "content_profiles",
    ):
        if directory.is_dir():
            return resolve_content_profile(directory, settings.content_profile_code)
    return resolve_content_profile(Path("/nonexistent"), settings.content_profile_code)
