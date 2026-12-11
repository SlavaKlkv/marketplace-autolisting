"""SSRF-матрица для UrlPolicy."""

import pytest

from app.enrichment import url_policy
from app.enrichment.url_policy import UrlPolicy, UrlPolicyViolation, default_resolver

PUBLIC = "93.184.216.34"


def _policy(mapping: dict[str, list[str]] | None = None, **kwargs: object) -> UrlPolicy:
    table = mapping if mapping is not None else {}
    return UrlPolicy(resolver=lambda host: table.get(host, [PUBLIC]), **kwargs)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("url", "reason"),
    [
        ("http://example.com/", "SCHEME_NOT_HTTPS"),
        ("ftp://example.com/", "SCHEME_NOT_HTTPS"),
        ("file:///etc/passwd", "SCHEME_NOT_HTTPS"),
        ("//example.com/", "SCHEME_NOT_HTTPS"),
        ("https://user:pw@example.com/", "USERINFO_NOT_ALLOWED"),
        ("https://user@example.com/", "USERINFO_NOT_ALLOWED"),
        ("https://@example.com/", "USERINFO_NOT_ALLOWED"),
        ("https://example.com:8443/", "PORT_NOT_ALLOWED"),
        ("https://example.com:22/", "PORT_NOT_ALLOWED"),
        ("https://example.com:99999/", "MALFORMED_URL"),
        ("https://[::1/", "MALFORMED_URL"),
        ("https:///path", "HOST_MISSING"),
        ("https://127.0.0.1/", "NON_PUBLIC_ADDRESS"),
        ("https://10.0.0.5/", "NON_PUBLIC_ADDRESS"),
        ("https://172.16.0.1/", "NON_PUBLIC_ADDRESS"),
        ("https://192.168.1.1/", "NON_PUBLIC_ADDRESS"),
        ("https://169.254.169.254/latest/meta-data", "NON_PUBLIC_ADDRESS"),
        ("https://100.64.0.1/", "NON_PUBLIC_ADDRESS"),
        ("https://0.0.0.0/", "NON_PUBLIC_ADDRESS"),
        ("https://224.0.0.1/", "NON_PUBLIC_ADDRESS"),
        ("https://[::1]/", "NON_PUBLIC_ADDRESS"),
        ("https://[fe80::1]/", "NON_PUBLIC_ADDRESS"),
        ("https://[fd00::1]/", "NON_PUBLIC_ADDRESS"),
        ("https://[::ffff:127.0.0.1]/", "NON_PUBLIC_ADDRESS"),
        ("https://[::ffff:169.254.169.254]/", "NON_PUBLIC_ADDRESS"),
        ("https://localhost/", "INTERNAL_HOSTNAME"),
        ("https://LOCALHOST./", "INTERNAL_HOSTNAME"),
        ("https://app.localhost/", "INTERNAL_HOSTNAME"),
        ("https://printer.local/", "INTERNAL_HOSTNAME"),
        ("https://svc.internal/", "INTERNAL_HOSTNAME"),
        ("https://metadata.google.internal/", "INTERNAL_HOSTNAME"),
        ("https://2130706433/", "NUMERIC_HOST_FORM"),
        ("https://0x7f.1/", "NUMERIC_HOST_FORM"),
        ("https://127.1/", "NUMERIC_HOST_FORM"),
    ],
)
def test_blocked(url: str, reason: str) -> None:
    decision = _policy().check(url)
    assert not decision.allowed
    assert decision.reason == reason


def test_public_url_allowed() -> None:
    decision = _policy().check("https://Example.COM./page?q=1")
    assert decision.allowed and decision.host == "example.com" and decision.ips == (PUBLIC,)
    assert _policy().check("https://example.com:443/").allowed
    assert _policy().check("https://[2606:4700:4700::1111]/").allowed
    assert _policy().check("https://93.184.216.34/").allowed


def test_dns_results_checked() -> None:
    policy = _policy({"evil.example": [PUBLIC, "127.0.0.1"], "nx.example": [], "v6.example": ["fe80::1%eth0"]})
    assert policy.check("https://evil.example/").reason == "NON_PUBLIC_ADDRESS"
    assert policy.check("https://nx.example/").reason == "DNS_UNRESOLVED"
    assert policy.check("https://v6.example/").reason == "NON_PUBLIC_ADDRESS"
    garbage = _policy({"bad.example": ["not-an-ip"]})
    assert garbage.check("https://bad.example/").reason == "NON_PUBLIC_ADDRESS"


def test_allowlist_and_denylist() -> None:
    policy = _policy(allowlist=["Shop.example", " "], denylist=["bad.shop.example"])
    assert policy.check("https://shop.example/").allowed
    assert policy.check("https://www.shop.example/").allowed
    assert policy.check("https://other.example/").reason == "DOMAIN_NOT_ALLOWLISTED"
    assert policy.check("https://notshop.example/").reason == "DOMAIN_NOT_ALLOWLISTED"
    assert policy.check("https://bad.shop.example/").reason == "DOMAIN_DENIED"
    assert policy.check("https://x.bad.shop.example/").reason == "DOMAIN_DENIED"


def test_denylist_wins_without_allowlist() -> None:
    assert _policy(denylist=["example.com"]).check("https://example.com/").reason == "DOMAIN_DENIED"


def test_ensure_allowed() -> None:
    policy = _policy()
    assert policy.ensure_allowed("https://example.com/").allowed
    with pytest.raises(UrlPolicyViolation) as info:
        policy.ensure_allowed("http://example.com/")
    assert info.value.decision.reason == "SCHEME_NOT_HTTPS"


def test_redirect_chain() -> None:
    policy = _policy()
    ok = policy.check_redirect_chain(["https://a.example/", "https://b.example/x"])
    assert ok.allowed and ok.host == "b.example"
    assert policy.check_redirect_chain([]).reason == "EMPTY_CHAIN"
    downgrade = policy.check_redirect_chain(["https://a.example/", "http://b.example/"])
    assert downgrade.reason == "REDIRECT_HOP_BLOCKED:SCHEME_NOT_HTTPS"
    to_private = policy.check_redirect_chain(["https://a.example/", "https://169.254.169.254/"])
    assert to_private.reason == "REDIRECT_HOP_BLOCKED:NON_PUBLIC_ADDRESS"
    too_long = ["https://a.example/"] * 5
    assert policy.check_redirect_chain(too_long).reason == "TOO_MANY_REDIRECTS"
    assert _policy(max_redirects=4).check_redirect_chain(too_long).allowed


def test_default_resolver(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_ok(host: str, port: object, type: int = 0) -> list[tuple[int, int, int, str, tuple[str, int]]]:  # noqa: A002
        return [(2, 1, 6, "", (PUBLIC, 0)), (2, 1, 6, "", (PUBLIC, 0))]

    monkeypatch.setattr(url_policy.socket, "getaddrinfo", fake_ok)
    assert default_resolver("example.com") == [PUBLIC]

    def fake_fail(host: str, port: object, type: int = 0) -> list[object]:  # noqa: A002
        raise OSError("nxdomain")

    monkeypatch.setattr(url_policy.socket, "getaddrinfo", fake_fail)
    assert default_resolver("nx.example") == []


def test_policy_uses_default_resolver_when_not_injected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(url_policy, "default_resolver", lambda host: ["127.0.0.1"])
    # Резолвер связывается в конструкторе после подмены → блокируется
    assert UrlPolicy().check("https://example.com/").reason == "NON_PUBLIC_ADDRESS"
