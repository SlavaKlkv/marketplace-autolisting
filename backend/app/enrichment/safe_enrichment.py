"""SAFE_ENRICHMENT: внешние значения только как кандидаты evidence, никогда как факты."""

import re
from typing import Any
from uuid import UUID, uuid4

from app.agents.contracts import EnrichmentResult
from app.enrichment.sanitize import sanitize_excerpt
from app.enrichment.url_policy import UrlPolicy
from app.providers.contracts import ExternalPageFetcher, ExternalSearchProvider
from app.providers.page_fetcher import PageFetchError
from app.schemas.enums import AssociationStatus, EnrichmentMode, EvidenceSourceType

# Поля цен/валют из веба не принимаются никогда
PRICE_FIELD_TOKENS = ("price", "cost", "amount", "currency", "цена", "стоимость")
_PRICE_VALUE_RE = re.compile(r"(?:[$€£₽¥]\s*\d|\d\s*(?:[$€£₽¥]|руб|usd|eur|rub|cny)\b)", re.IGNORECASE)
_LINE_TEMPLATE = r"(?im)^[ \t]*(?:{aliases})[ \t]*[:：][ \t]*(\S[^\n]*?)[ \t]*$"
MAX_VALUE_CHARS = 300


def is_price_field(field_name: str) -> bool:
    """Поле относится к ценам/валютам и не может обогащаться из внешних источников."""
    lowered = field_name.lower()
    return any(token in lowered for token in PRICE_FIELD_TOKENS)


class SafeEnrichmentService:
    """Ищет страницы, безопасно загружает фрагменты и выделяет кандидатов вида «Поле: значение»."""

    def __init__(
        self,
        search: ExternalSearchProvider,
        fetcher: ExternalPageFetcher,
        *,
        policy: UrlPolicy,
        external_search_enabled: bool,
        max_results: int = 5,
        field_aliases: dict[str, tuple[str, ...]] | None = None,
    ) -> None:
        self._search = search
        self._fetcher = fetcher
        self._policy = policy
        self._enabled = external_search_enabled
        self._max_results = max_results
        self._aliases = field_aliases or {}

    def enrich(
        self,
        *,
        processing_job_id: UUID,
        product_id: UUID,
        query_terms: list[str],
        target_fields: list[str],
        known_facts: dict[str, Any] | None = None,
        mode: EnrichmentMode = EnrichmentMode.SAFE_ENRICHMENT,
    ) -> EnrichmentResult:
        """Возвращает кандидатов EXTERNAL_WEB/CANDIDATE; факты источника не затрагиваются."""
        if mode != EnrichmentMode.SAFE_ENRICHMENT:
            return EnrichmentResult(skipped_reason="MODE_OFF")
        if not self._enabled:
            return EnrichmentResult(skipped_reason="EXTERNAL_SEARCH_DISABLED")
        facts = known_facts or {}
        result = EnrichmentResult()
        wanted: list[str] = []
        for name in dict.fromkeys(target_fields):
            if is_price_field(name):
                result.rejected.append({"target_field": name, "reason": "PRICE_FIELD_FORBIDDEN"})
            elif facts.get(name) not in (None, ""):
                result.rejected.append({"target_field": name, "reason": "SOURCE_FACT_PRESENT"})
            else:
                wanted.append(name)
        query = " ".join(term.strip() for term in query_terms if term.strip())
        if not wanted or not query:
            result.skipped_reason = "NOTHING_TO_ENRICH"
            return result
        for hit in self._search.search(query=query, limit=self._max_results)[: self._max_results]:
            self._process_hit(hit, wanted, result, processing_job_id, product_id)
        return result

    def _process_hit(
        self,
        hit: dict[str, Any],
        wanted: list[str],
        result: EnrichmentResult,
        processing_job_id: UUID,
        product_id: UUID,
    ) -> None:
        """Обрабатывает один результат поиска: политика URL, загрузка, извлечение кандидатов."""
        url = str(hit.get("url", ""))
        decision = self._policy.check(url)
        if not decision.allowed:
            result.rejected.append({"url": url, "reason": f"URL_BLOCKED:{decision.reason}"})
            return
        try:
            page = self._fetcher.fetch_excerpt(url=url)
        except PageFetchError as exc:
            result.rejected.append({"url": url, "reason": f"FETCH_FAILED:{exc.code}"})
            return
        excerpt = sanitize_excerpt(str(page.get("excerpt", "")))
        for name in wanted:
            value = self._extract_value(excerpt, name)
            if value is None:
                continue
            if _PRICE_VALUE_RE.search(value):
                result.rejected.append({"url": url, "target_field": name, "reason": "PRICE_VALUE_FORBIDDEN"})
                continue
            result.candidates.append(
                {
                    "id": uuid4(),
                    "processing_job_id": processing_job_id,
                    "target_field": name,
                    "association_status": AssociationStatus.CANDIDATE,
                    "source_type": EvidenceSourceType.EXTERNAL_WEB,
                    "raw_value": value,
                    "normalized_candidate": value,
                    "extraction_route": None,
                    "linked_entity_id": product_id,
                    "source_url": page.get("url", url),
                    "source_domain": page.get("domain") or decision.host,
                    "title": sanitize_excerpt(str(hit.get("title", "")), max_chars=200),
                }
            )

    def _extract_value(self, excerpt: str, field_name: str) -> str | None:
        """Ищет строку «alias: значение» для поля; возвращает первое непустое значение."""
        aliases = (field_name, *self._aliases.get(field_name, ()))
        pattern = _LINE_TEMPLATE.format(aliases="|".join(re.escape(a) for a in aliases))
        match = re.search(pattern, excerpt)
        if match is None:
            return None
        value = match.group(1).strip()[:MAX_VALUE_CHARS]
        return value or None
