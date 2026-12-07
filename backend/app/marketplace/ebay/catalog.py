"""Catalog API eBay: поиск кандидатов по GTIN/MPN; ePID принимается только после подтверждения пользователем."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from app.errors import AppError, ErrorCategory
from app.marketplace.base import ListingDraft
from app.marketplace.ebay.http import EbayHttp

# Catalog API поддерживает: AU, CA (en), DE, ES, FR, GB, IT, US. На остальных площадках шаг пропускается
# без ошибки — листинг строится через Taxonomy/Inventory API.
CATALOG_SUPPORTED_MARKETPLACES = frozenset(
    {"EBAY_AU", "EBAY_CA", "EBAY_DE", "EBAY_ES", "EBAY_FR", "EBAY_GB", "EBAY_IT", "EBAY_US"}
)


class CatalogCandidate(BaseModel):
    """Кандидат каталожного продукта. `epid` НЕ применяется автоматически."""

    epid: str
    title: str = ""
    brand: str | None = None
    mpns: list[str] = Field(default_factory=list)
    gtins: list[str] = Field(default_factory=list)
    image_url: str | None = None
    aspects: dict[str, list[str]] = Field(default_factory=dict)


class CatalogSearchResult(BaseModel):
    """Результат поиска; `skipped=True` — площадка не поддерживается Catalog API (не ошибка)."""

    skipped: bool = False
    skip_reason: str | None = None
    candidates: list[CatalogCandidate] = Field(default_factory=list)


class EpidNotConfirmedError(AppError):
    """Попытка применить ePID без подтверждения пользователем."""

    def __init__(self) -> None:
        super().__init__(
            code="EPID_NOT_CONFIRMED",
            message="ePID можно применить только после явного подтверждения пользователем.",
            category=ErrorCategory.BUSINESS_VALIDATION,
        )


def _parse_candidate(item: dict[str, Any]) -> CatalogCandidate:
    image = item.get("image")
    aspects: dict[str, list[str]] = {}
    raw_aspects = item.get("aspects")
    if isinstance(raw_aspects, list):
        for aspect in raw_aspects:
            if isinstance(aspect, dict) and aspect.get("localizedName"):
                aspects[str(aspect["localizedName"])] = [str(v) for v in aspect.get("localizedValues", [])]
    brand = item.get("brand")
    return CatalogCandidate(
        epid=str(item.get("epid", "")),
        title=str(item.get("title", "")),
        brand=str(brand) if brand else None,
        mpns=[str(v) for v in item.get("mpn", [])] if isinstance(item.get("mpn"), list) else [],
        gtins=[str(v) for v in item.get("gtin", [])] if isinstance(item.get("gtin"), list) else [],
        image_url=str(image.get("imageUrl")) if isinstance(image, dict) and image.get("imageUrl") else None,
        aspects=aspects,
    )


class CatalogApi:
    """Commerce Catalog API (`v1_beta`, application token)."""

    def __init__(self, http: EbayHttp) -> None:
        self._http = http

    def is_supported(self, marketplace_id: str | None = None) -> bool:
        """Поддерживает ли площадка Catalog API."""
        return (marketplace_id or self._http.marketplace_id) in CATALOG_SUPPORTED_MARKETPLACES

    def search_candidates(
        self,
        *,
        gtin: str | None = None,
        mpn: str | None = None,
        aspect_filter: str | None = None,
        limit: int = 10,
        marketplace_id: str | None = None,
    ) -> CatalogSearchResult:
        """Ищет продукты по GTIN или MPN (+ aspect_filter). Неподдерживаемая площадка — чистый пропуск."""
        marketplace = marketplace_id or self._http.marketplace_id
        if marketplace not in CATALOG_SUPPORTED_MARKETPLACES:
            return CatalogSearchResult(
                skipped=True,
                skip_reason=f"Catalog API не поддерживает {marketplace}; используйте Taxonomy/Inventory API.",
            )
        if not gtin and not mpn:
            raise AppError(
                code="CATALOG_QUERY_REQUIRED",
                message="Для поиска в каталоге нужен GTIN или MPN.",
                category=ErrorCategory.BUSINESS_VALIDATION,
            )
        params: dict[str, str | int] = {"limit": limit}
        if gtin:
            params["gtin"] = gtin
        if mpn:
            params["mpn"] = mpn
        if aspect_filter:
            params["aspect_filter"] = aspect_filter
        payload = self._http.get_json(
            "/commerce/catalog/v1_beta/product_summary/search",
            bucket="catalog",
            token="application",
            params=params,
            headers={"X-EBAY-C-MARKETPLACE-ID": marketplace},
        )
        candidates = [_parse_candidate(item) for item in payload.get("productSummaries", []) if isinstance(item, dict)]
        return CatalogSearchResult(candidates=[c for c in candidates if c.epid])


def apply_confirmed_epid(draft: ListingDraft, candidate: CatalogCandidate, *, confirmed_by_user: bool) -> ListingDraft:
    """Возвращает копию черновика с ePID. Без `confirmed_by_user=True` бросает `EpidNotConfirmedError`."""
    if not confirmed_by_user:
        raise EpidNotConfirmedError()
    return draft.model_copy(update={"epid": candidate.epid, "epid_confirmed": True})
