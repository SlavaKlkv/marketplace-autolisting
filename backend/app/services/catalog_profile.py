"""Загрузка YAML/JSON CatalogProfile в PostgreSQL и назначение на задачу."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any
from uuid import UUID

from sqlalchemy.orm import Session
import yaml

from app.models import CatalogProfile, CatalogProfileAssignment
from app.schemas.domain import CatalogProfileContract


def _fingerprint_config(config: dict[str, Any]) -> str:
    payload = json.dumps(config, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def load_profile_file(path: Path) -> CatalogProfileContract:
    """Читает и валидирует файл профиля каталога."""
    raw_text = path.read_text(encoding="utf-8")
    if path.suffix.lower() in {".yaml", ".yml"}:
        data = yaml.safe_load(raw_text)
    else:
        data = json.loads(raw_text)
    if not isinstance(data, dict):
        raise ValueError(f"Профиль {path} должен быть объектом JSON/YAML")
    raw_config = data.get("config")
    config: dict[str, Any] = raw_config if isinstance(raw_config, dict) else data
    code = str(data.get("code") or path.stem)
    version = str(data.get("version") or "1")
    title = str(data.get("title") or code)
    fingerprint = str(data.get("fingerprint") or _fingerprint_config(config))
    return CatalogProfileContract(
        code=code,
        version=version,
        fingerprint=fingerprint,
        title=title,
        config=config,
    )


def upsert_catalog_profile(session: Session, contract: CatalogProfileContract) -> CatalogProfile:
    """Создаёт или обновляет версию профиля в PostgreSQL."""
    existing = (
        session.query(CatalogProfile)
        .filter(CatalogProfile.code == contract.code, CatalogProfile.version == contract.version)
        .one_or_none()
    )
    if existing is None:
        existing = CatalogProfile(
            code=contract.code,
            version=contract.version,
            fingerprint=contract.fingerprint,
            title=contract.title,
            config=contract.config,
            is_active=True,
        )
        session.add(existing)
    else:
        existing.fingerprint = contract.fingerprint
        existing.title = contract.title
        existing.config = contract.config
        existing.is_active = True
    session.flush()
    return existing


def assign_profile_to_job(
    session: Session,
    *,
    processing_job_id: UUID,
    profile: CatalogProfile,
    scope_type: str = "job",
    source_document_id: UUID | None = None,
    page_id: UUID | None = None,
    page_from: int | None = None,
    page_to: int | None = None,
) -> CatalogProfileAssignment:
    """Назначает профиль на задачу/документ/диапазон страниц."""
    assignment = CatalogProfileAssignment(
        processing_job_id=processing_job_id,
        catalog_profile_id=profile.id,
        profile_code=profile.code,
        profile_version=profile.version,
        profile_fingerprint=profile.fingerprint,
        scope_type=scope_type,
        source_document_id=source_document_id,
        page_id=page_id,
        page_from=page_from,
        page_to=page_to,
    )
    session.add(assignment)
    session.flush()
    return assignment


def load_profiles_from_directory(session: Session, directory: Path) -> list[CatalogProfile]:
    """Загружает все YAML/JSON профили из каталога configs."""
    loaded: list[CatalogProfile] = []
    for path in sorted(directory.glob("*")):
        if path.suffix.lower() not in {".yaml", ".yml", ".json"}:
            continue
        contract = load_profile_file(path)
        loaded.append(upsert_catalog_profile(session, contract))
    return loaded
