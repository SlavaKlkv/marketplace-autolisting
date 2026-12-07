"""SSRF-политика URL: только https, публичные адреса, allow/deny-листы доменов."""

from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
import ipaddress
import socket
from urllib.parse import urlsplit

Resolver = Callable[[str], list[str]]

_BLOCKED_SUFFIXES = (".localhost", ".local", ".internal", ".intranet", ".lan", ".home.arpa")
_BLOCKED_HOSTS = frozenset({"localhost", "metadata.google.internal", "metadata"})
_DEFAULT_MAX_REDIRECTS = 3


@dataclass(frozen=True, slots=True)
class UrlDecision:
    """Решение политики: разрешён ли URL, причина отказа и проверенные IP."""

    allowed: bool
    reason: str = "OK"
    host: str | None = None
    ips: tuple[str, ...] = field(default_factory=tuple)


class UrlPolicyViolation(PermissionError):
    """URL нарушает политику безопасности."""

    def __init__(self, decision: UrlDecision) -> None:
        super().__init__(decision.reason)
        self.decision = decision


def default_resolver(host: str) -> list[str]:
    """Разрешает имя через DNS; ошибка разрешения даёт пустой список (будет отказ)."""
    try:
        infos = socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
    except OSError:
        return []
    return sorted({str(info[4][0]) for info in infos})


def _domain_matches(host: str, domains: Iterable[str]) -> bool:
    """Совпадение домена: точное или поддомен."""
    return any(host == d or host.endswith("." + d) for d in domains)


def _is_public_ip(raw: str) -> bool:
    """Публичный глобальный адрес; IPv4-mapped IPv6 проверяется как IPv4."""
    try:
        address = ipaddress.ip_address(raw.split("%", 1)[0])
    except ValueError:
        return False
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped is not None:
        address = address.ipv4_mapped
    return address.is_global and not address.is_multicast


class UrlPolicy:
    """Проверяет URL и цепочки редиректов; DNS-резолвер подменяется в тестах."""

    def __init__(
        self,
        allowlist: Iterable[str] = (),
        denylist: Iterable[str] = (),
        *,
        resolver: Resolver | None = None,
        max_redirects: int = _DEFAULT_MAX_REDIRECTS,
    ) -> None:
        self._allowlist = tuple(d.strip().lower().strip(".") for d in allowlist if d.strip())
        self._denylist = tuple(d.strip().lower().strip(".") for d in denylist if d.strip())
        self._resolver = resolver or default_resolver
        self._max_redirects = max_redirects

    def check(self, url: str) -> UrlDecision:
        """Проверяет URL; пустой allowlist означает отсутствие ограничения по доменам (SSRF-проверки остаются)."""
        try:
            parts = urlsplit(url.strip())
            port = parts.port
        except ValueError:
            return UrlDecision(False, "MALFORMED_URL")
        if parts.scheme.lower() != "https":
            return UrlDecision(False, "SCHEME_NOT_HTTPS")
        if parts.username is not None or parts.password is not None or "@" in parts.netloc:
            return UrlDecision(False, "USERINFO_NOT_ALLOWED")
        if port not in (None, 443):
            return UrlDecision(False, "PORT_NOT_ALLOWED")
        host = (parts.hostname or "").lower().rstrip(".")
        if not host:
            return UrlDecision(False, "HOST_MISSING")
        return self._check_host(host)

    def _check_host(self, host: str) -> UrlDecision:
        """Проверка имени хоста: IP-литералы, служебные имена, списки и результат DNS."""
        try:
            literal: str | None = str(ipaddress.ip_address(host))
        except ValueError:
            literal = None
        if literal is None:
            if host in _BLOCKED_HOSTS or host.endswith(_BLOCKED_SUFFIXES):
                return UrlDecision(False, "INTERNAL_HOSTNAME", host)
            if host.rsplit(".", 1)[-1].isdigit() or host.startswith("0x"):
                return UrlDecision(False, "NUMERIC_HOST_FORM", host)
        if _domain_matches(host, self._denylist):
            return UrlDecision(False, "DOMAIN_DENIED", host)
        if self._allowlist and not _domain_matches(host, self._allowlist):
            return UrlDecision(False, "DOMAIN_NOT_ALLOWLISTED", host)
        ips = [literal] if literal else self._resolver(host)
        if not ips:
            return UrlDecision(False, "DNS_UNRESOLVED", host)
        if not all(_is_public_ip(ip) for ip in ips):
            return UrlDecision(False, "NON_PUBLIC_ADDRESS", host, tuple(ips))
        return UrlDecision(True, "OK", host, tuple(ips))

    def ensure_allowed(self, url: str) -> UrlDecision:
        """Возвращает решение или бросает `UrlPolicyViolation`."""
        decision = self.check(url)
        if not decision.allowed:
            raise UrlPolicyViolation(decision)
        return decision

    def check_redirect_chain(self, urls: list[str]) -> UrlDecision:
        """Проверяет цепочку [исходный, редирект1, ...]: лимит длины и политика каждого звена."""
        if not urls:
            return UrlDecision(False, "EMPTY_CHAIN")
        if len(urls) - 1 > self._max_redirects:
            return UrlDecision(False, "TOO_MANY_REDIRECTS")
        last = UrlDecision(False, "EMPTY_CHAIN")
        for url in urls:
            last = self.check(url)
            if not last.allowed:
                return UrlDecision(False, f"REDIRECT_HOP_BLOCKED:{last.reason}", last.host, last.ips)
        return last
