"""Маршруты снимка курсов задачи."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.cards.schemas import FxRatesResponse, FxRefreshResponse
from app.api.v1.job_access import get_processing_job_or_404
from app.api.v1.stage5_deps import get_exchange_rate_provider
from app.deps import get_sync_session
from app.models import ProductCard
from app.providers.contracts import ExchangeRateProvider
from app.providers.fx import ExchangeRateError, SnapshotExchangeRates, normalize_iso_currency
from app.services import card_versioning as versioning
from app.services.currency_catalog import get_currency_catalog
from app.services.localization import required_fx_pairs

router = APIRouter(prefix="/cards", tags=["cards · fx"])


@router.get("/fx-rates", response_model=FxRatesResponse)
def get_fx_rates(
    base: str = "USD",
    targets: str | None = None,
    provider: ExchangeRateProvider = Depends(get_exchange_rate_provider),
) -> FxRatesResponse:
    """Возвращает актуальные курсы из базовой валюты в запрошенные валюты."""
    base_code = normalize_iso_currency(base)
    rates: dict[str, str] = {base_code: "1"}
    raw_targets = targets if targets is not None else ",".join(get_currency_catalog().enabled_codes())
    for raw_target in raw_targets.split(","):
        cleaned = raw_target.strip()
        if not cleaned:
            continue
        target_code = normalize_iso_currency(cleaned)
        if target_code == base_code:
            rates[target_code] = "1"
            continue
        try:
            rate = provider.get_rate(base_currency=base_code, target_currency=target_code)
            rates[target_code] = format(rate, "f")
        except ExchangeRateError:
            continue
    source = str(getattr(provider, "last_source", "static"))
    return FxRatesResponse(base=base_code, source=source, rates=rates)


@router.post("/jobs/{job_id}/fx-snapshot", response_model=FxRefreshResponse)
def refresh_fx_snapshot(
    job_id: UUID,
    session: Session = Depends(get_sync_session),
    provider: ExchangeRateProvider = Depends(get_exchange_rate_provider),
) -> FxRefreshResponse:
    """Фиксирует новый снимок курса задачи и применяет его ко всем карточкам (новые PENDING-версии)."""
    get_processing_job_or_404(session, job_id)
    cards = (
        session.execute(
            select(ProductCard).where(ProductCard.processing_job_id == job_id, ProductCard.is_latest.is_(True))
        )
        .scalars()
        .all()
    )
    pairs = sorted(
        {pair for card in cards for pair in required_fx_pairs((card.payload.get("price") or {}).get("currency"))}
    )
    snapshot = SnapshotExchangeRates.capture(
        provider, processing_job_id=job_id, pairs=pairs, provider_name=type(provider).__name__
    )
    snapshot.persist(session)
    results = versioning.apply_fx_snapshot_to_job(session, job_id, snapshot, actor="fx-refresh")
    session.commit()
    created = sum(1 for result in results if result.created)
    return FxRefreshResponse(
        snapshot_fingerprint=snapshot.fingerprint,
        rates=snapshot.summary()["rates"],
        new_versions=created,
        unchanged=len(results) - created,
    )
