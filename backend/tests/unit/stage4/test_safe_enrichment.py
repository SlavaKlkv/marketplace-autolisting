"""Тесты SafeEnrichmentService, page fetcher и NullSearchProvider."""

from typing import Any
from uuid import uuid4

import httpx
import pytest

from app.enrichment.safe_enrichment import SafeEnrichmentService, is_price_field
from app.enrichment.url_policy import UrlPolicy
from app.providers.page_fetcher import PageFetchError, PolicyPageFetcher
from app.providers.web_search import NullSearchProvider, TavilySearchProvider, build_search_provider
from app.schemas.enums import AssociationStatus, EnrichmentMode, EvidenceSourceType

PUBLIC = "93.184.216.34"
JOB, PRODUCT = uuid4(), uuid4()


def _policy(**kwargs: Any) -> UrlPolicy:
    return UrlPolicy(resolver=lambda host: [PUBLIC], **kwargs)


class FakeSearch:
    def __init__(self, hits: list[dict[str, Any]]) -> None:
        self.hits = hits
        self.queries: list[str] = []

    def search(self, *, query: str, limit: int = 5) -> list[dict[str, Any]]:
        self.queries.append(query)
        return self.hits


class FakeFetcher:
    def __init__(self, pages: dict[str, Any]) -> None:
        self.pages = pages
        self.calls: list[str] = []

    def fetch_excerpt(self, *, url: str) -> dict[str, Any]:
        self.calls.append(url)
        page = self.pages[url]
        if isinstance(page, Exception):
            raise page
        return page


def _service(
    hits: list[dict[str, Any]], pages: dict[str, Any], **kwargs: Any
) -> tuple[SafeEnrichmentService, FakeFetcher]:
    fetcher = FakeFetcher(pages)
    params: dict[str, Any] = {"policy": _policy(), "external_search_enabled": True, "max_results": 2}
    params.update(kwargs)
    return SafeEnrichmentService(FakeSearch(hits), fetcher, **params), fetcher


def _enrich(service: SafeEnrichmentService, **kwargs: Any) -> Any:
    params: dict[str, Any] = {
        "processing_job_id": JOB,
        "product_id": PRODUCT,
        "query_terms": ["Acme", " ", "AB-1"],
        "target_fields": ["material"],
    }
    params.update(kwargs)
    return service.enrich(**params)


def test_candidates_are_external_web_candidates() -> None:
    url = "https://shop.example/p/1"
    service, _ = _service(
        [{"url": url, "title": "<b>Acme AB-1</b>"}],
        {url: {"url": url, "domain": "shop.example", "excerpt": "Материал: нержавеющая сталь\nЦвет: чёрный"}},
        field_aliases={"material": ("Материал",)},
    )
    result = _enrich(service, target_fields=["material", "color", "material"])
    assert [c["target_field"] for c in result.candidates] == ["material"]
    candidate = result.candidates[0]
    assert candidate["source_type"] == EvidenceSourceType.EXTERNAL_WEB
    assert candidate["association_status"] == AssociationStatus.CANDIDATE
    assert candidate["raw_value"] == "нержавеющая сталь" and candidate["source_domain"] == "shop.example"
    assert candidate["linked_entity_id"] == PRODUCT and candidate["title"] == "Acme AB-1"
    assert result.skipped_reason is None


def test_gated_by_mode_and_flag() -> None:
    service, fetcher = _service([], {})
    assert _enrich(service, mode=EnrichmentMode.OFF).skipped_reason == "MODE_OFF"
    disabled, fetcher = _service([{"url": "https://a.example/"}], {}, external_search_enabled=False)
    assert _enrich(disabled).skipped_reason == "EXTERNAL_SEARCH_DISABLED"
    assert fetcher.calls == []


def test_price_fields_and_known_facts_rejected() -> None:
    service, _ = _service([], {})
    result = _enrich(
        service,
        target_fields=["price", "source_price_amount", "Цена", "currency", "material"],
        known_facts={"material": "дерево"},
    )
    reasons = {r["target_field"]: r["reason"] for r in result.rejected}
    assert reasons["price"] == reasons["Цена"] == reasons["currency"] == "PRICE_FIELD_FORBIDDEN"
    assert reasons["material"] == "SOURCE_FACT_PRESENT"
    assert result.candidates == [] and result.skipped_reason == "NOTHING_TO_ENRICH"
    assert is_price_field("unit_cost") and not is_price_field("material")


def test_nothing_to_enrich_without_query() -> None:
    service, _ = _service([], {})
    assert _enrich(service, query_terms=[" "]).skipped_reason == "NOTHING_TO_ENRICH"


def test_blocked_urls_and_fetch_errors_recorded() -> None:
    ok = "https://ok.example/p"
    service, fetcher = _service(
        [
            {"url": "http://insecure.example/"},
            {"url": "https://127.0.0.1/admin"},
            {"url": ok},
            {"url": "https://third.example/ignored-by-max-results"},
        ],
        {ok: PageFetchError("HTTP_ERROR")},
        max_results=3,
    )
    result = _enrich(service)
    reasons = [r["reason"] for r in result.rejected]
    assert reasons == ["URL_BLOCKED:SCHEME_NOT_HTTPS", "URL_BLOCKED:NON_PUBLIC_ADDRESS", "FETCH_FAILED:HTTP_ERROR"]
    assert fetcher.calls == [ok]


def test_web_price_values_rejected_and_missing_values_skipped() -> None:
    url = "https://ok.example/p"
    page = {"url": url, "excerpt": "note: $19.99\nweight:\ncolor: red"}
    service, _ = _service([{"url": url}], {url: page})
    result = _enrich(service, target_fields=["note", "weight", "color", "size"])
    assert [c["target_field"] for c in result.candidates] == ["color"]
    assert result.candidates[0]["source_domain"] == "ok.example"
    assert result.candidates[0]["source_url"] == url
    assert result.rejected == [{"url": url, "target_field": "note", "reason": "PRICE_VALUE_FORBIDDEN"}]


def test_null_search_provider() -> None:
    assert NullSearchProvider().search(query="x", limit=3) == []


def test_tavily_search_provider_normalizes_results() -> None:
    captured: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        import json

        captured.append(json.loads(request.content))
        return httpx.Response(
            200,
            json={
                "results": [
                    {"url": "https://shop.example.com/item/1", "title": "Товар 1", "content": "Описание 1"},
                    {"url": "", "title": "Без URL"},
                    {"url": "https://other.example.org/p", "title": "Товар 2", "content": "Описание 2"},
                ]
            },
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))
    provider = TavilySearchProvider(api_key="tvly-secret", client=client)
    hits = provider.search(query="  лампа настольная  ", limit=2)
    assert captured == [
        {"api_key": "tvly-secret", "query": "лампа настольная", "max_results": 2, "search_depth": "basic"}
    ]
    assert hits == [
        {
            "url": "https://shop.example.com/item/1",
            "title": "Товар 1",
            "domain": "shop.example.com",
            "snippet": "Описание 1",
        },
        {
            "url": "https://other.example.org/p",
            "title": "Товар 2",
            "domain": "other.example.org",
            "snippet": "Описание 2",
        },
    ]
    assert provider.search(query="   ", limit=5) == []


def test_build_search_provider_selects_by_api_key() -> None:
    from app.config import Settings
    from app.providers.web_search import FallbackSearchProvider, SearxngSearchProvider

    assert isinstance(
        build_search_provider(
            Settings(external_search_enabled=False, enrichment_search_api_key="", enrichment_searxng_url="")
        ),
        NullSearchProvider,
    )
    assert isinstance(
        build_search_provider(
            Settings(
                external_search_enabled=True,
                enrichment_search_api_key="",
                enrichment_searxng_url="http://searxng:8080/search",
            )
        ),
        SearxngSearchProvider,
    )
    fallback = build_search_provider(
        Settings(
            external_search_enabled=True,
            enrichment_search_api_key="tvly-123",
            enrichment_searxng_url="http://searxng:8080/search",
        )
    )
    assert isinstance(fallback, FallbackSearchProvider)
    assert isinstance(fallback._primary, TavilySearchProvider)
    assert isinstance(fallback._fallback, SearxngSearchProvider)


# --- PolicyPageFetcher ---


def _fetcher(handler: Any, **kwargs: Any) -> PolicyPageFetcher:
    client = httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=False)
    return PolicyPageFetcher(_policy(), client=client, **kwargs)


def test_fetch_excerpt_sanitizes_and_limits() -> None:
    body = "<html><script>x()</script><p>Цвет: красный</p>" + "z" * 5000 + "</html>"

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text=body, headers={"content-type": "text/html; charset=utf-8"})

    page = _fetcher(handler, max_bytes=200, max_excerpt_chars=50).fetch_excerpt(url="https://ok.example/p")
    assert page["truncated"] is True and page["domain"] == "ok.example"
    assert page["excerpt"].startswith("Цвет: красный") and len(page["excerpt"]) <= 50
    small = _fetcher(lambda r: httpx.Response(200, text="ok", headers={"content-type": "text/plain"}))
    assert small.fetch_excerpt(url="https://ok.example/")["truncated"] is False


def test_fetch_follows_safe_redirects_and_blocks_unsafe() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/start":
            return httpx.Response(302, headers={"location": "/final"})
        if request.url.path == "/evil":
            return httpx.Response(302, headers={"location": "https://169.254.169.254/latest"})
        if request.url.path == "/noloc":
            return httpx.Response(302)
        return httpx.Response(200, text="done", headers={"content-type": "text/plain"})

    fetcher = _fetcher(handler)
    assert fetcher.fetch_excerpt(url="https://ok.example/start")["url"] == "https://ok.example/final"
    with pytest.raises(PageFetchError) as evil:
        fetcher.fetch_excerpt(url="https://ok.example/evil")
    assert evil.value.code == "URL_POLICY" and "NON_PUBLIC_ADDRESS" in str(evil.value)
    with pytest.raises(PageFetchError) as noloc:
        fetcher.fetch_excerpt(url="https://ok.example/noloc")
    assert noloc.value.code == "REDIRECT_WITHOUT_LOCATION"


def test_fetch_rejects_policy_status_type_and_network_errors() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/404":
            return httpx.Response(404, text="nope", headers={"content-type": "text/html"})
        if request.url.path == "/bin":
            return httpx.Response(200, content=b"\x00", headers={"content-type": "application/octet-stream"})
        raise httpx.ConnectError("boom")

    fetcher = _fetcher(handler)
    for url, code in [
        ("http://ok.example/", "URL_POLICY"),
        ("https://ok.example/404", "HTTP_ERROR"),
        ("https://ok.example/bin", "UNSUPPORTED_CONTENT_TYPE"),
        ("https://ok.example/net", "NETWORK_ERROR"),
    ]:
        with pytest.raises(PageFetchError) as info:
            fetcher.fetch_excerpt(url=url)
        assert info.value.code == code


def test_fetcher_builds_default_client() -> None:
    fetcher = PolicyPageFetcher(_policy(), timeout_seconds=1.0)
    assert fetcher._client.follow_redirects is False
    fetcher._client.close()
