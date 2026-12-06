"""ORM-модели настроек проекта, предпочтений и конвертации валют."""

from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import DateTime, ForeignKey, Numeric, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class ProjectSettings(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Глобальные настройки проекта (изменения не затрагивают уже запущенные jobs)."""

    __tablename__ = "project_settings"
    __table_args__ = (UniqueConstraint("key", name="uq_project_settings_key"),)

    key: Mapped[str] = mapped_column(String(128), nullable=False)
    value: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    description: Mapped[str | None] = mapped_column(String(512))


class UserPreference(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Пользовательские предпочтения канала/локали."""

    __tablename__ = "user_preferences"
    __table_args__ = (UniqueConstraint("external_user_id", "key", name="uq_user_pref_key"),)

    external_user_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    key: Mapped[str] = mapped_column(String(128), nullable=False)
    value: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)


class PriceConversion(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Снимок конвертации валют, согласованный на задачу."""

    __tablename__ = "price_conversions"

    processing_job_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("processing_jobs.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    from_currency: Mapped[str] = mapped_column(String(3), nullable=False)
    to_currency: Mapped[str] = mapped_column(String(3), nullable=False)
    rate: Mapped[Decimal] = mapped_column(Numeric(18, 8), nullable=False)
    provider: Mapped[str | None] = mapped_column(String(64))
    rate_timestamp: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    snapshot_fingerprint: Mapped[str] = mapped_column(String(128), nullable=False)
